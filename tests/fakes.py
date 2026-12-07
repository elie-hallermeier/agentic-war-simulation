import json
import re

from sim.llm import SendResult, ServerDown
from sim.schemas import PLAYERS

ORDER_ID = re.compile(r"\bt\d{2}-[a-z_]+-\d+\b")


def player_reply(action: str = "Hold current positions.", assessment: str = "Steady.") -> str:
    return json.dumps({"assessment": assessment,
                       "orders": [{"action": action, "target": "none", "commit": {}}],
                       "public_statement": "We remain committed to our people."})


def narration_reply() -> str:
    return json.dumps({"israel_view": "A quiet period.", "hamas_view": "A quiet period.",
                       "pa_view": "A quiet period.", "chronicle": "Nothing major happened."})


def rulings_for(message: str, category: str = "other") -> str:
    ids = sorted(set(ORDER_ID.findall(message)))
    return json.dumps({"rulings": [{"order_id": order_id, "category": category, "scale": "small", "p_success": 0.5,
                                    "arena": "gaza", "reason": "Routine."} for order_id in ids]})


def auto_send():
    def send(messages, schema, temperature, role):
        if role in PLAYERS:
            text = player_reply()
        elif role == "adjudication":
            text = rulings_for(messages[-1]["content"])
        elif role == "narration":
            text = narration_reply()
        else:
            raise ValueError(f"unknown role {role}")
        return SendResult(text, 100, 50)
    return send


def scripted_send(script: dict[str, list[str]], fallback=None):
    queues = {role: list(texts) for role, texts in script.items()}

    def send(messages, schema, temperature, role):
        if queues.get(role):
            return SendResult(queues[role].pop(0), 100, 50)
        if fallback:
            return fallback(messages, schema, temperature, role)
        raise AssertionError(f"no scripted reply left for {role}")
    return send


def recording_send(inner):
    calls = []

    def send(messages, schema, temperature, role):
        calls.append((role, [dict(message) for message in messages]))
        return inner(messages, schema, temperature, role)
    return send, calls


def crash_on(inner, role: str, call_number: int):
    seen = {"count": 0}

    def send(messages, schema, temperature, call_role):
        if call_role == role:
            seen["count"] += 1
            if seen["count"] == call_number:
                raise RuntimeError(f"crash on {role} call {call_number}")
        return inner(messages, schema, temperature, call_role)
    return send


def down_send():
    def send(messages, schema, temperature, role):
        raise ServerDown("connection refused")
    return send
