import pytest

from sim.llm import LLMClient, RequestRejected, SendResult, ServerDown, ServerUnavailable, strip_thinking
from sim.schemas import PlayerReply
from tests.fakes import down_send, player_reply, recording_send, scripted_send

VALID_REPLY = player_reply()
MESSAGES = [{"role": "system", "content": "You lead."}, {"role": "user", "content": "Report."}]


def flaky_send(failures: int):
    calls = {"count": 0}

    def send(messages, schema, temperature, role):
        calls["count"] += 1
        if calls["count"] <= failures:
            raise ServerDown("connection refused")
        return SendResult(VALID_REPLY, 100, 50)
    return send


def test_first_try():
    result = LLMClient(scripted_send({"israel": [VALID_REPLY]})).complete(MESSAGES, PlayerReply, 0.8, "israel")
    assert result.attempts == 1 and result.error is None and result.role == "israel"
    assert isinstance(result.parsed, PlayerReply) and result.raw == VALID_REPLY


def test_two_invalid_then_valid():
    client = LLMClient(scripted_send({"israel": ["{bad", '{"orders": []}', VALID_REPLY]}))
    result = client.complete(MESSAGES, PlayerReply, 0.8, "israel")
    assert result.attempts == 3 and result.parsed is not None


def test_three_invalid_gives_none():
    result = LLMClient(scripted_send({"israel": ["{bad"] * 3})).complete(MESSAGES, PlayerReply, 0.8, "israel")
    assert result.parsed is None and result.attempts == 3 and "Invalid JSON" in result.error and result.raw == "{bad"


def test_reask_carries_the_error():
    send, calls = recording_send(scripted_send({"israel": ['{"orders": []}', VALID_REPLY]}))
    LLMClient(send).complete(MESSAGES, PlayerReply, 0.8, "israel")
    second_call = calls[1][1]
    assert second_call[-2] == {"role": "assistant", "content": '{"orders": []}'}
    assert "not valid JSON for the required format" in second_call[-1]["content"]
    assert "assessment" in second_call[-1]["content"]


def test_think_block_stripped():
    assert strip_thinking("<think>plan\nmore</think>\n{}") == "{}"
    result = LLMClient(scripted_send({"israel": ["<think>weigh options</think>" + VALID_REPLY]})).complete(
        MESSAGES, PlayerReply, 0.8, "israel")
    assert result.parsed is not None and result.attempts == 1


def test_caller_messages_untouched():
    messages = [dict(message) for message in MESSAGES]
    LLMClient(scripted_send({"israel": ["{bad", VALID_REPLY]})).complete(messages, PlayerReply, 0.8, "israel")
    assert messages == MESSAGES


def test_tokens_are_summed_over_attempts():
    result = LLMClient(scripted_send({"israel": ["{bad", VALID_REPLY]})).complete(MESSAGES, PlayerReply, 0.8, "israel")
    assert result.prompt_tokens == 200 and result.completion_tokens == 100


def test_waits_for_server_then_succeeds():
    waits = []
    result = LLMClient(flaky_send(failures=1), sleep=waits.append).complete(MESSAGES, PlayerReply, 0.8, "israel")
    assert waits == [10] and result.parsed is not None


def test_backoff_grows_then_caps():
    waits = []
    LLMClient(flaky_send(failures=7), sleep=waits.append).complete(MESSAGES, PlayerReply, 0.8, "israel")
    assert waits == [10, 20, 40, 80, 120, 120, 120]


def test_gives_up_after_max_wait():  # Review Focus 1
    waits = []
    client = LLMClient(down_send(), max_wait_seconds=30, sleep=waits.append, clock=lambda: 0.0)
    with pytest.raises(ServerUnavailable):
        client.complete(MESSAGES, PlayerReply, 0.8, "israel")
    assert waits == [10, 20]


def test_json_found_inside_fences_and_prose():  # review I5
    for text in ["```json\n" + VALID_REPLY + "\n```", "Here is my decision:\n" + VALID_REPLY,
                 "<think>weighing the options\n" + VALID_REPLY]:
        result = LLMClient(scripted_send({"israel": [text]})).complete(MESSAGES, PlayerReply, 0.8, "israel")
        assert result.parsed is not None and result.attempts == 1


def test_truncated_reply_flagged():  # review I5
    def send(messages, schema, temperature, role):
        return SendResult(VALID_REPLY[:40], 100, 2000, "length")
    result = LLMClient(send).complete(MESSAGES, PlayerReply, 0.8, "israel")
    assert result.truncated and result.parsed is None


def test_rejected_request_is_a_failed_call():  # review I5
    def send(messages, schema, temperature, role):
        raise RequestRejected("context length exceeded")
    result = LLMClient(send).complete(MESSAGES, PlayerReply, 0.8, "israel")
    assert result.parsed is None and result.attempts == 1 and result.error.startswith("request rejected")


def test_wait_counts_time_spent_in_failed_calls():  # review I5
    clock = {"now": 0.0}

    def send(messages, schema, temperature, role):
        clock["now"] += 500
        raise ServerDown("timed out")
    waits = []
    client = LLMClient(send, max_wait_seconds=1000, sleep=waits.append, clock=lambda: clock["now"])
    with pytest.raises(ServerUnavailable):
        client.complete(MESSAGES, PlayerReply, 0.8, "israel")
    assert waits == [10]


def test_rejections_in_a_row_stop_the_batch():  # review I5, found by the unload test
    calls = {"count": 0}

    def send(messages, schema, temperature, role):
        calls["count"] += 1
        if calls["count"] == 3:
            return SendResult(VALID_REPLY, 100, 50)
        raise RequestRejected("context length exceeded")
    client = LLMClient(send)
    results = [client.complete(MESSAGES, PlayerReply, 0.8, "israel") for _ in range(7)]
    assert results[2].parsed is not None and all(result.parsed is None for result in results[3:])
    with pytest.raises(ServerUnavailable, match="rejected 5 calls in a row"):
        client.complete(MESSAGES, PlayerReply, 0.8, "israel")
