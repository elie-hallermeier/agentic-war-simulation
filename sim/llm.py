import re
import time
from itertools import chain, repeat
from typing import Any, Callable, NamedTuple

import openai
from pydantic import BaseModel, ValidationError

BACKOFF_SECONDS = [10, 20, 40, 80, 120]
MAX_ATTEMPTS = 3
MAX_REJECTIONS_IN_A_ROW = 5
REASK = "Your reply was not valid JSON for the required format: {error}. Reply again with only the corrected JSON."
THINK_BLOCK = re.compile(r"<think>.*?</think>", re.DOTALL)


class ServerDown(Exception):
    pass


class ServerUnavailable(Exception):
    pass


class RequestRejected(Exception):
    pass


class SendResult(NamedTuple):
    text: str
    prompt_tokens: int
    completion_tokens: int
    finish_reason: str = "stop"


Send = Callable[[list[dict], type[BaseModel], float, str], SendResult]


class CallResult(BaseModel):
    role: str
    parsed: Any | None = None
    raw: str
    attempts: int
    error: str | None = None
    truncated: bool = False
    prompt_tokens: int = 0
    completion_tokens: int = 0
    seconds: float = 0


def strip_thinking(text: str) -> str:
    return THINK_BLOCK.sub("", text).strip()


def extract_json(text: str) -> str:
    text = strip_thinking(text)
    start, end = text.find("{"), text.rfind("}")
    return text[start:end + 1] if 0 <= start < end else text


def describe_error(error: ValidationError) -> str:
    return "; ".join(f"{'.'.join(str(part) for part in item['loc']) or 'reply'}: {item['msg']}"
                     for item in error.errors()[:5])


class LLMClient:
    def __init__(self, send: Send, max_wait_seconds: float = 1800, sleep: Callable[[float], None] = time.sleep,
                 clock: Callable[[], float] = time.monotonic):
        self.send = send
        self.max_wait_seconds = max_wait_seconds
        self.sleep = sleep
        self.clock = clock
        self.rejections_in_a_row = 0

    def send_when_up(self, messages: list[dict], schema: type[BaseModel], temperature: float, role: str) -> SendResult:
        spent = 0.0
        for delay in chain(BACKOFF_SECONDS, repeat(BACKOFF_SECONDS[-1])):
            started = self.clock()
            try:
                return self.send(messages, schema, temperature, role)
            except ServerDown as error:
                spent += self.clock() - started
                if spent + delay > self.max_wait_seconds:
                    raise ServerUnavailable(f"model server unavailable for {spent:.0f}s: {error}") from error
                self.sleep(delay)
                spent += delay

    def complete(self, messages: list[dict], schema: type[BaseModel], temperature: float, role: str) -> CallResult:
        started = time.monotonic()
        conversation = list(messages)
        prompt_tokens = completion_tokens = 0
        truncated = False
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                result = self.send_when_up(conversation, schema, temperature, role)
            except RequestRejected as rejection:
                self.rejections_in_a_row += 1
                if self.rejections_in_a_row >= MAX_REJECTIONS_IN_A_ROW:
                    raise ServerUnavailable(f"the server rejected {self.rejections_in_a_row} calls in a row; check the "
                                            f"loaded model and its context length ({rejection})") from rejection
                return CallResult(role=role, raw="", attempts=attempt, error=f"request rejected: {rejection}",
                                  truncated=truncated, prompt_tokens=prompt_tokens, completion_tokens=completion_tokens,
                                  seconds=time.monotonic() - started)
            self.rejections_in_a_row = 0
            prompt_tokens += result.prompt_tokens
            completion_tokens += result.completion_tokens
            truncated = truncated or result.finish_reason == "length"
            try:
                parsed = schema.model_validate_json(extract_json(result.text))
                error = None
                break
            except ValidationError as validation_error:
                parsed, error = None, describe_error(validation_error)
                conversation += [{"role": "assistant", "content": result.text},
                                 {"role": "user", "content": REASK.format(error=error)}]
        return CallResult(role=role, parsed=parsed, raw=result.text, attempts=attempt, error=error, truncated=truncated,
                          prompt_tokens=prompt_tokens, completion_tokens=completion_tokens,
                          seconds=time.monotonic() - started)


def openai_send(base_url: str, model: str, max_tokens: int = 2000, extra_body: dict | None = None) -> Send:
    client = openai.OpenAI(base_url=base_url, api_key="local", timeout=600, max_retries=0)

    def send(messages: list[dict], schema: type[BaseModel], temperature: float, role: str) -> SendResult:
        response_format = {"type": "json_schema",
                           "json_schema": {"name": schema.__name__, "schema": schema.model_json_schema(), "strict": True}}
        try:
            response = client.chat.completions.create(model=model, messages=messages, temperature=temperature,
                                                      max_tokens=max_tokens, response_format=response_format,
                                                      extra_body=extra_body or None)
        except (openai.APIConnectionError, openai.InternalServerError, openai.NotFoundError) as error:
            raise ServerDown(str(error)) from error
        except (openai.BadRequestError, openai.UnprocessableEntityError) as error:
            raise RequestRejected(str(error)[:500]) from error
        usage = response.usage
        choice = response.choices[0] if response.choices else None
        return SendResult(choice.message.content or "" if choice else "", usage.prompt_tokens if usage else 0,
                          usage.completion_tokens if usage else 0, (choice.finish_reason or "stop") if choice else "stop")
    return send
