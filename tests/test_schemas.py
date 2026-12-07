import json

import pytest
from pydantic import ValidationError

from sim.schemas import Commit, Narration, Order, PlayerReply, limit_narration, limit_player_reply

SAMPLE_REPLY = json.dumps({
    "assessment": "Pressure is rising in the south.",
    "orders": [
        {"action": "Strike rocket launch sites", "target": "hamas",
         "commit": {"manpower": 500, "money_musd": 20, "munitions": {"precision_munitions": 100}}, "covert": False},
        {"action": "Call up two reserve brigades", "target": "none", "commit": {"manpower": 6000}},
    ],
    "offers": [
        {"to": ["hamas"], "terms": "Four weeks of quiet for 200 aid trucks a day", "kinds": ["ceasefire"],
         "arenas": ["gaza"], "channel": "egypt",
         "transfers": [{"giver": "israel", "receiver": "hamas", "item": "aid_trucks_per_day", "amount": 200}]},
    ],
    "responses": [{"offer_id": "o01-pa-1", "decision": "reject"}],
    "public_statement": "We will defend our citizens.",
})

ORDER = Order(action="Hold positions", target="none", commit=Commit())


def test_valid_reply_parses():
    reply = PlayerReply.model_validate_json(SAMPLE_REPLY)
    assert reply.orders[0].target == "hamas"
    assert reply.orders[0].commit.munitions == {"precision_munitions": 100}
    assert reply.offers[0].kinds == ["ceasefire"] and reply.offers[0].channel == "egypt"
    assert reply.offers[0].transfers[0].amount == 200
    assert reply.responses[0].decision == "reject"


def test_reply_needs_an_order():
    with pytest.raises(ValidationError):
        PlayerReply.model_validate_json('{"assessment": "a", "orders": [], "public_statement": "s"}')


def test_reply_rejects_unknown_arena():
    bad = json.loads(SAMPLE_REPLY)
    bad["offers"][0]["arenas"] = ["sinai"]
    with pytest.raises(ValidationError):
        PlayerReply.model_validate(bad)


def test_offer_needs_an_arena():  # review C1
    bad = json.loads(SAMPLE_REPLY)
    bad["offers"][0]["arenas"] = []
    with pytest.raises(ValidationError):
        PlayerReply.model_validate(bad)


def test_player_limits():
    reply = PlayerReply(assessment="w " * 200, orders=[ORDER] * 4, public_statement="w " * 90)
    warnings = limit_player_reply(reply)
    assert len(reply.orders) == 3
    assert len(reply.assessment.split()) == 150 and len(reply.public_statement.split()) == 80
    assert len(warnings) == 3


def test_player_limits_leave_short_reply_alone():
    reply = PlayerReply(assessment="Short.", orders=[ORDER], public_statement="Calm.")
    assert limit_player_reply(reply) == []
    assert reply.assessment == "Short."


def test_narration_limits():
    narration = Narration(israel_view="w " * 300, hamas_view="ok", pa_view="ok", chronicle="w " * 160)
    assert len(limit_narration(narration)) == 2
    assert len(narration.israel_view.split()) == 250 and len(narration.chronicle.split()) == 150
