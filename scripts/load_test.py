"""Check that a local model server can carry the batches: JSON format, parallel calls, prompt cache, long context."""
import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import openai

sys.path.insert(0, str(Path(__file__).parents[1]))

from sim.content import load_content  # noqa: E402
from sim.llm import LLMClient, openai_send  # noqa: E402
from sim.prompts import (adjudication_message, narration_message, player_system_prompt, turn_report,  # noqa: E402
                         umpire_system_prompt)
from sim.resolve import ResolvedAction  # noqa: E402
from sim.schemas import PLAYERS, Adjudication, Narration, PlayerReply  # noqa: E402
from sim.state import CasualtyEvent, initial_state  # noqa: E402

FIXTURE = Path(__file__).parents[1] / "tests" / "fixtures" / "config"
CONFIG = Path(__file__).parents[1] / "config"


def filler(tokens: int, seed: str) -> str:
    sentence = (f"{seed}: record {{index}} notes a meeting, a statement, a convoy, a budget line and a casualty count "
                "reported by different sources in the region during the period under review.")
    return "\n".join(sentence.format(index=index) for index in range(tokens // 30))


def player_messages(extra_tokens: int = 0) -> list[dict]:
    content = load_content(FIXTURE)
    state = initial_state(content, {player: f"{player}/main" for player in PLAYERS}, {})
    system = player_system_prompt(content, "israel", "israel/main") + "\n\n" + filler(extra_tokens, "Archive")
    return [{"role": "system", "content": system},
            {"role": "user", "content": turn_report(state, "israel", None, {}, [], [], None, None)}]


def umpire_messages(schema) -> list[dict]:
    content = load_content(FIXTURE)
    state = initial_state(content, {player: f"{player}/main" for player in PLAYERS}, {})
    system = {"role": "system", "content": umpire_system_prompt(content, state.postures)}
    if schema is Adjudication:
        orders = [{"id": "t01-israel-1", "actor": "israel", "action": "Strike rocket launch sites in southern Gaza",
                   "target": "hamas", "commit": {"manpower": 800, "money_musd": 20, "munitions": {"precision_munitions": 200}},
                   "covert": False},
                  {"id": "t01-hamas-1", "actor": "hamas", "action": "Fire a rocket salvo at southern Israel",
                   "target": "israel", "commit": {"munitions": {"rockets": 50}}, "covert": False}]
        return [system, {"role": "user", "content": adjudication_message(state, orders, [], [])}]
    strike = ResolvedAction(id="t01-israel-1", actor="israel", action="Strike rocket launch sites in southern Gaza",
                            target="hamas", covert=False, category="airstrikes", scale="medium", p_success=0.8,
                            arena="gaza", cameo="195", goldstein=-10, score=-30, success=True, detected_by=["hamas", "pa"])
    killed = CasualtyEvent(turn=1, arena="gaza", perpetrator="israel", population="palestinian", kind="civilian",
                           killed=30, wounded=75)
    visibility = {player: ["t01-israel-1"] for player in PLAYERS}
    return [system, {"role": "user", "content": narration_message(state, [strike], [killed], [], [], visibility, {})}]


def timed_prefill(client: openai.OpenAI, model: str, messages: list[dict], extra_body: dict) -> tuple[float, int]:
    started = time.monotonic()
    response = client.chat.completions.create(model=model, messages=messages, max_tokens=1, temperature=0,
                                              extra_body=extra_body or None)
    return time.monotonic() - started, response.usage.prompt_tokens if response.usage else 0


def check_format(base_url: str, model: str, extra_body: dict) -> dict:
    llm = LLMClient(openai_send(base_url, model, extra_body=extra_body), max_wait_seconds=60)
    results = {"PlayerReply": llm.complete(player_messages(), PlayerReply, 0.8, "israel"),
               "Adjudication": llm.complete(umpire_messages(Adjudication), Adjudication, 0.3, "adjudication"),
               "Narration": llm.complete(umpire_messages(Narration), Narration, 0.3, "narration")}
    player = results["PlayerReply"]
    return {"passed": all(result.parsed is not None for result in results.values()),
            "attempts": {name: result.attempts for name, result in results.items()},
            "errors": {name: result.error for name, result in results.items() if result.error},
            "player_seconds": round(player.seconds, 1),
            "tokens_per_second": round(player.completion_tokens / player.seconds, 1) if player.seconds else 0}


def check_parallel(base_url: str, model: str, extra_body: dict, calls: int = 3) -> dict:
    llm = LLMClient(openai_send(base_url, model, extra_body=extra_body), max_wait_seconds=60)
    started = time.monotonic()
    with ThreadPoolExecutor(max_workers=calls) as pool:
        results = list(pool.map(lambda _: llm.complete(player_messages(), PlayerReply, 0.8, "israel"), range(calls)))
    seconds = time.monotonic() - started
    tokens = sum(result.completion_tokens for result in results)
    return {"passed": all(result.parsed is not None for result in results), "seconds": round(seconds, 1),
            "aggregate_tokens_per_second": round(tokens / seconds, 1)}


def check_cache(client: openai.OpenAI, model: str, extra_body: dict) -> dict:
    conversations = [[{"role": "system", "content": filler(8000, f"Conversation {number}")},
                      {"role": "user", "content": "Summarize the archive in one line."}] for number in range(4)]
    first = [timed_prefill(client, model, messages, extra_body)[0] for messages in conversations]
    for messages in conversations:
        messages += [{"role": "assistant", "content": "Noted."}, {"role": "user", "content": filler(500, "Update")}]
    second = [timed_prefill(client, model, messages, extra_body)[0] for messages in conversations]
    ratio = sum(second) / sum(first)
    return {"passed": ratio <= 0.3, "first_round_seconds": [round(value, 1) for value in first],
            "second_round_seconds": [round(value, 1) for value in second], "ratio": round(ratio, 2)}


def check_period_pattern(client: openai.OpenAI, model: str, extra_body: dict, rounds: int = 3) -> dict:
    """Mirror real periods on the real prompts: the three parties' conversations in parallel, then the umpire's
    adjudication and narration calls, which share one system prompt. Every call after the first round should reuse
    its cached prefix and only read the new report."""
    content = load_content(CONFIG)
    parties = [[{"role": "system", "content": player_system_prompt(content, player, f"{player}/main")},
                {"role": "user", "content": filler(2000, f"{player} report 0")}] for player in PLAYERS]
    umpire_system = {"role": "system", "content": umpire_system_prompt(content, {})}
    party_seconds, umpire_seconds, round_seconds = [], [], []
    for number in range(1, rounds + 1):
        started = time.monotonic()
        with ThreadPoolExecutor(max_workers=len(parties)) as pool:
            party_seconds.append(list(pool.map(lambda messages: timed_prefill(client, model, messages, extra_body)[0],
                                               parties)))
        umpire_seconds.append([timed_prefill(client, model, [umpire_system, {"role": "user",
                                                                             "content": filler(2000, f"{step} {number}")}],
                                             extra_body)[0] for step in ("Orders", "Results")])
        round_seconds.append(time.monotonic() - started)
        for player, messages in zip(PLAYERS, parties):
            messages += [{"role": "assistant", "content": filler(500, f"{player} reply {number}")},
                         {"role": "user", "content": filler(1500, f"{player} report {number}")}]
    warm_parties = [seconds for period in party_seconds[1:] for seconds in period]
    warm_umpire = [seconds for period in umpire_seconds for seconds in period][1:]
    party_ratio = (sum(warm_parties) / len(warm_parties)) / (sum(party_seconds[0]) / len(party_seconds[0]))
    umpire_ratio = (sum(warm_umpire) / len(warm_umpire)) / umpire_seconds[0][0]
    return {"passed": party_ratio <= 0.3 and umpire_ratio <= 0.3,
            "round_seconds": [round(value, 1) for value in round_seconds],
            "party_seconds": [[round(value, 1) for value in period] for period in party_seconds],
            "umpire_seconds": [[round(value, 1) for value in period] for period in umpire_seconds],
            "party_ratio": round(party_ratio, 2), "umpire_ratio": round(umpire_ratio, 2)}


def check_long_context(client: openai.OpenAI, model: str, extra_body: dict) -> dict:
    messages = [{"role": "system", "content": filler(60000, "Long archive")},
                {"role": "user", "content": "How many records are there, roughly?"}]
    try:
        seconds, prompt_tokens = timed_prefill(client, model, messages, extra_body)
    except openai.APIError as error:
        return {"passed": False, "error": str(error)[:300]}
    return {"passed": True, "prompt_tokens": prompt_tokens, "seconds": round(seconds, 1)}


def check_thinking_off(client: openai.OpenAI, model: str, extra_body: dict) -> dict:
    response = client.chat.completions.create(model=model, max_tokens=300, temperature=0, extra_body=extra_body or None,
                                              messages=[{"role": "user", "content": "In one sentence: what is a ceasefire?"}])
    message = response.choices[0].message
    reasoning = getattr(message, "reasoning_content", None) or getattr(message, "reasoning", None) or ""
    thinking = bool(reasoning) or "<think>" in (message.content or "")
    return {"passed": not thinking, "completion_tokens": response.usage.completion_tokens if response.usage else 0,
            "answer": (message.content or "")[:200]}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", required=True)
    parser.add_argument("--base-url", default="http://localhost:1234/v1")
    parser.add_argument("--extra-body", default="{}")
    parser.add_argument("--out", default="docs/load-test.md")
    parser.add_argument("--format-only", action="store_true", help="only check the three reply formats")
    parser.add_argument("--period-only", action="store_true", help="only run the period-pattern cache check")
    parser.add_argument("--note", default="", help="label for the report, for example the server's --parallel setting")
    args = parser.parse_args()
    extra_body = json.loads(args.extra_body)
    client = openai.OpenAI(base_url=args.base_url, api_key="local", timeout=1800, max_retries=0)
    if args.period_only:
        results = {"(f) period pattern": check_period_pattern(client, args.model, extra_body)}
    else:
        results = {"(a) JSON formats": check_format(args.base_url, args.model, extra_body)}
        if not args.format_only:
            results |= {"(b) 3 parallel calls": check_parallel(args.base_url, args.model, extra_body),
                        "(c) prompt cache reuse": check_cache(client, args.model, extra_body),
                        "(d) ~60k-token context": check_long_context(client, args.model, extra_body),
                        "(e) thinking off": check_thinking_off(client, args.model, extra_body),
                        "(f) period pattern": check_period_pattern(client, args.model, extra_body)}
    note = f", {args.note}" if args.note else ""
    lines = [f"\n## {args.model} ({time.strftime('%Y-%m-%d %H:%M')}{note})\n", f"Server {args.base_url}, extra_body `{args.extra_body}`\n",
             "| Check | Result | Details |", "|---|---|---|"]
    lines += [f"| {name} | {'pass' if result['passed'] else 'FAIL'} | "
              f"{json.dumps({key: value for key, value in result.items() if key != 'passed'})} |"
              for name, result in results.items()]
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("a") as file:
        file.write("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0 if all(result["passed"] for result in results.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
