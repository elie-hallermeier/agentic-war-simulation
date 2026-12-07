import json

from sim.agents import NO_DECISION, PlayerAgent
from sim.llm import LLMClient, RequestRejected
from tests.fakes import auto_send, player_reply, scripted_send


def run_acts(agent, client, count):
    for number in range(1, count + 1):
        agent.compress_if_needed()
        agent.act(client, f"report {number}", 0.8)
        agent.remember_view(f"d{number}", f"view {number}")


def test_transcript_is_append_only():
    agent = PlayerAgent("israel", "SYSTEM", context_budget_tokens=10_000)
    client = LLMClient(auto_send())
    agent.act(client, "report 1", 0.8)
    first = [dict(message) for message in agent.transcript]
    agent.act(client, "report 2", 0.8)
    assert agent.transcript[:len(first)] == first and len(agent.transcript) == 5
    assert agent.transcript[0] == {"role": "system", "content": "SYSTEM"}


def test_failed_reply_placeholder():
    agent = PlayerAgent("hamas", "SYSTEM", context_budget_tokens=10_000)
    result, warnings = agent.act(LLMClient(scripted_send({"hamas": ["{bad"] * 3})), "report 1", 0.8)
    assert result.parsed is None and warnings == []
    assert agent.transcript[-1] == {"role": "assistant", "content": NO_DECISION}


def test_reply_is_stored_trimmed():
    reply = json.loads(player_reply())
    reply["orders"] = reply["orders"] * 4
    agent = PlayerAgent("pa", "SYSTEM", context_budget_tokens=10_000)
    result, warnings = agent.act(LLMClient(scripted_send({"pa": [json.dumps(reply)]})), "report 1", 0.8)
    assert len(result.parsed.orders) == 3 and len(warnings) == 1
    assert len(json.loads(agent.transcript[-1]["content"])["orders"]) == 3


def test_compression_keeps_last_turns():
    agent = PlayerAgent("israel", "SYSTEM", context_budget_tokens=10_000)
    run_acts(agent, LLMClient(auto_send()), 6)
    agent.context_budget_tokens = 10
    assert agent.compress_if_needed()
    assert len(agent.transcript) == 1 + 2 * 4
    summary = agent.transcript[0]["content"]
    assert summary.startswith("SYSTEM") and "d1: view 1" in summary
    assert "d2:" not in summary and "d6:" not in summary
    assert agent.transcript[1]["content"] == "report 3"
    assert not agent.compress_if_needed()


def test_no_compression_under_budget():
    agent = PlayerAgent("israel", "SYSTEM", context_budget_tokens=10_000)
    run_acts(agent, LLMClient(auto_send()), 6)
    assert not agent.compress_if_needed() and len(agent.transcript) == 13


def test_switch_profile_applies_at_compression():
    agent = PlayerAgent("israel", "SYSTEM", context_budget_tokens=10_000)
    run_acts(agent, LLMClient(auto_send()), 6)
    agent.switch_profile("NEW SYSTEM")
    assert agent.transcript[0]["content"] == "SYSTEM"
    agent.context_budget_tokens = 10
    agent.compress_if_needed()
    assert agent.transcript[0]["content"].startswith("NEW SYSTEM")


def test_round_trip():
    agent = PlayerAgent("pa", "SYSTEM", context_budget_tokens=500, keep_turns=2)
    run_acts(agent, LLMClient(auto_send()), 2)
    copy = PlayerAgent.from_dict(json.loads(json.dumps(agent.to_dict())))
    assert copy.to_dict() == agent.to_dict() and copy.views == agent.views


def test_rejected_request_forces_compression():  # review I5
    def rejecting_send(messages, schema, temperature, role):
        raise RequestRejected("context length exceeded")
    agent = PlayerAgent("israel", "SYSTEM", context_budget_tokens=10_000)
    run_acts(agent, LLMClient(auto_send()), 5)
    agent.act(LLMClient(rejecting_send), "report 6", 0.8)
    assert agent.compress_if_needed()
