import json
from collections import Counter

import pytest

from sim.engine import GameConfig, run_game
from sim.llm import LLMClient
from sim.schemas import ARENAS, PLAYERS, ForcedEvent, ForcedOrder
from sim.state import load_state
from tests.fakes import auto_send, crash_on, player_reply, recording_send, rulings_for, scripted_send


def cfg(**changes):
    base = dict(experiment="test", game_id="game-0001", seed=7, turns=3, model="fake", base_url="http://fake",
                profiles={player: f"{player}/main" for player in PLAYERS})
    return GameConfig(**(base | changes))


def records(game_dir):
    return [json.loads(line) for line in (game_dir / "turns.jsonl").read_text().splitlines()]


def test_three_turn_game_folder(tmp_path, content):
    outcome = run_game(cfg(), content, LLMClient(auto_send()), tmp_path / "g")
    assert len(records(tmp_path / "g")) == 3
    assert (tmp_path / "g/DONE").exists() and (tmp_path / "g/state/turn_03.json.gz").exists()
    assert (tmp_path / "g/agents/turn_03.json.gz").exists() and (tmp_path / "g/chronicle.md").exists()
    assert set(outcome) == {"headline", *ARENAS}
    assert json.loads((tmp_path / "g/outcome.json").read_text()) == outcome
    config = json.loads((tmp_path / "g/config.json").read_text())
    assert config["seed"] == 7 and "umpire_system_prompt" in config and set(config["player_system_prompts"]) == set(PLAYERS)


def test_turn_record_fields(tmp_path, content):
    run_game(cfg(turns=1), content, LLMClient(auto_send()), tmp_path / "g")
    record = records(tmp_path / "g")[0]
    assert record["turn"] == 1 and record["date"] == "2026-12-07"
    assert set(record) >= {"players", "orders", "adjudication", "resolved", "casualties", "diplomacy", "random_events",
                           "leadership_changes", "summary", "narration", "warnings"}
    assert [order["id"] for order in record["orders"]] == ["t01-israel-1", "t01-hamas-1", "t01-pa-1"]
    assert record["players"]["hamas"]["reply"]["public_statement"] and "report" in record["players"]["hamas"]
    assert record["adjudication"]["unadjudicated"] == [] and record["narration"]["parsed"]["chronicle"]
    assert len(record["resolved"]) == 3 and record["summary"]["headline"] == "stable_calm"


def test_five_calls_per_turn(tmp_path, content):
    send, calls = recording_send(auto_send())
    run_game(cfg(), content, LLMClient(send), tmp_path / "g")
    assert Counter(role for role, _ in calls) == {"israel": 3, "hamas": 3, "pa": 3, "adjudication": 3, "narration": 3}


def test_reports_carry_dates_views_and_statements(tmp_path, content):
    run_game(cfg(turns=2), content, LLMClient(auto_send()), tmp_path / "g")
    report = records(tmp_path / "g")[1]["players"]["israel"]["report"]
    assert "21 December 2026" in report and "A quiet period." in report and "We remain committed" in report


def test_resume_matches_uninterrupted(tmp_path, content):  # Review Focus 2
    run_game(cfg(turns=4), content, LLMClient(auto_send()), tmp_path / "a")
    with pytest.raises(RuntimeError):
        run_game(cfg(turns=4), content, LLMClient(crash_on(auto_send(), "narration", 3)), tmp_path / "b")
    assert not (tmp_path / "b/DONE").exists() and len(records(tmp_path / "b")) == 2
    run_game(cfg(turns=4), content, LLMClient(auto_send()), tmp_path / "b")
    assert load_state(tmp_path / "b/state/turn_04.json.gz") == load_state(tmp_path / "a/state/turn_04.json.gz")
    assert [record["turn"] for record in records(tmp_path / "b")] == [1, 2, 3, 4]


def test_resume_ignores_half_written_line(tmp_path, content):
    with pytest.raises(RuntimeError):
        run_game(cfg(turns=2), content, LLMClient(crash_on(auto_send(), "narration", 2)), tmp_path / "g")
    with (tmp_path / "g/turns.jsonl").open("a") as file:
        file.write('{"turn": 2, "da')
    run_game(cfg(turns=2), content, LLMClient(auto_send()), tmp_path / "g")
    assert [record["turn"] for record in records(tmp_path / "g")] == [1, 2]


def test_failed_player_is_no_action(tmp_path, content):
    send = scripted_send({"hamas": ["{bad"] * 3}, fallback=auto_send())
    run_game(cfg(turns=2), content, LLMClient(send), tmp_path / "g")
    first, second = records(tmp_path / "g")
    assert first["players"]["hamas"]["reply"] is None and first["players"]["hamas"]["error"]
    assert "hamas" not in {order["actor"] for order in first["orders"]}
    assert "hamas" in {order["actor"] for order in second["orders"]}


def test_forced_order_and_event(tmp_path, content):
    config = cfg(turns=2, forced_orders=[ForcedOrder(turn=2, actor="israel", action="Open a large aid corridor", target="hamas")],
                 forced_events=[ForcedEvent(turn=2, event="mass_casualty_attack")])
    run_game(config, content, LLMClient(auto_send()), tmp_path / "g")
    second = records(tmp_path / "g")[1]
    assert second["orders"][0] == {"id": "t02-israel-1", "actor": "israel", "action": "Open a large aid corridor",
                                   "target": "hamas", "commit": {}, "covert": False, "forced": True}
    assert [order["id"] for order in second["orders"] if order["actor"] == "israel"] == ["t02-israel-1", "t02-israel-2"]
    assert "Your leadership has already decided: Open a large aid corridor" in second["players"]["israel"]["report"]
    assert second["random_events"] == ["mass_casualty_attack"]
    assert {"arena": "west_bank", "population": "israeli", "killed": 20}.items() <= second["casualties"][0].items()


def test_umpire_never_sees_assessments(tmp_path, content):
    def send(messages, schema, temperature, role):
        if role in PLAYERS:
            return auto_send()(messages, schema, temperature, role)._replace(text=player_reply(assessment="SECRET-ASSESSMENT"))
        return auto_send()(messages, schema, temperature, role)
    recorder, calls = recording_send(send)
    run_game(cfg(turns=2), content, LLMClient(recorder), tmp_path / "g")
    umpire_text = json.dumps([messages for role, messages in calls if role in ("adjudication", "narration")])
    assert "SECRET-ASSESSMENT" not in umpire_text and "Hold current positions." in umpire_text


def test_leadership_note_reaches_player(tmp_path, content):
    strike = player_reply(action="Kill the top Hamas leader").replace('"target": "none"', '"target": "hamas"')
    killing = json.loads(rulings_for("t01-israel-1 t01-hamas-1 t01-pa-1"))
    israel_ruling = next(ruling for ruling in killing["rulings"] if ruling["order_id"] == "t01-israel-1")
    israel_ruling |= {"category": "targeted_killing", "scale": "large", "p_success": 1.0}
    send = scripted_send({"israel": [strike], "adjudication": [json.dumps(killing)]}, fallback=auto_send())
    run_game(cfg(turns=2), content, LLMClient(send), tmp_path / "g")
    first, second = records(tmp_path / "g")
    assert first["leadership_changes"][0]["actor"] == "hamas" and first["leadership_changes"][0]["new_profile"] == "hamas/alt"
    assert "Leadership change" in second["players"]["hamas"]["report"]
    assert "alternative test profile" in second["players"]["hamas"]["report"]


def test_offer_then_acceptance_forms_agreement(tmp_path, content):
    offer = json.loads(player_reply())
    offer["offers"] = [{"to": ["pa"], "terms": "Joint security talks", "kinds": ["security"], "arenas": ["west_bank"],
                        "channel": "direct"}]
    accept = json.loads(player_reply())
    accept["responses"] = [{"offer_id": "o01-israel-1", "decision": "accept"}]
    send = scripted_send({"israel": [json.dumps(offer)], "pa": [player_reply(), json.dumps(accept)]}, fallback=auto_send())
    run_game(cfg(turns=2), content, LLMClient(send), tmp_path / "g")
    first, second = records(tmp_path / "g")
    assert "o01-israel-1" in second["players"]["pa"]["report"]
    assert [a["category"] for a in first["resolved"] if a["category"].startswith("diplomacy")] == ["diplomacy_offer"]
    assert [a["category"] for a in second["resolved"] if a["category"].startswith("diplomacy")] == ["diplomacy_accept"]
    assert second["diplomacy"]["agreements_formed"][0]["parties"] == ["israel", "pa"]


def test_hostile_reply_is_cleaned_not_crashed(tmp_path, content):  # review C1, C3, I2
    hostile = json.loads(player_reply(action="Strike Hamas rocket units"))
    hostile["orders"][0]["target"] = "Hamas"
    hostile["offers"] = [{"to": ["Palestinian Authority"], "terms": "Security talks", "kinds": ["security"],
                          "arenas": ["west_bank"], "channel": "direct",
                          "transfers": [{"giver": "pa", "receiver": "israel", "item": "money_musd", "amount": -100000}]}]
    rulings = json.loads(rulings_for("t01-israel-1 t01-hamas-1 t01-pa-1"))
    next(r for r in rulings["rulings"] if r["order_id"] == "t01-israel-1").update(category="airstrikes", scale="large",
                                                                                   p_success=0.9)
    send = scripted_send({"israel": [json.dumps(hostile)], "adjudication": [json.dumps(rulings)]}, fallback=auto_send())
    run_game(cfg(turns=1), content, LLMClient(send), tmp_path / "g")
    record = records(tmp_path / "g")[0]
    assert record["orders"][0]["target"] == "hamas"
    assert [event["population"] for event in record["casualties"]] == ["palestinian", "palestinian"]
    assert record["diplomacy"]["offers"][0]["to"] == ["pa"] and record["diplomacy"]["offers"][0]["transfers"] == []


def test_offers_stay_private(tmp_path, content):  # review C2
    content.rules.intel["hamas"]["pa"] = 0.0
    offer = json.loads(player_reply())
    offer["offers"] = [{"to": ["israel"], "terms": "Quiet coordination talks", "kinds": ["security"],
                        "arenas": ["west_bank"], "channel": "direct"}]
    run_game(cfg(turns=1), content, LLMClient(scripted_send({"pa": [json.dumps(offer)]}, fallback=auto_send())),
             tmp_path / "g")
    message = records(tmp_path / "g")[0]["narration"]["user_message"]
    seen = dict(line.removeprefix("- ").split(" saw: ") for line in message.splitlines() if " saw: " in line)
    assert "t01-pa-d1" in seen["israel"] and "t01-pa-d1" not in seen["hamas"]
    assert "offers made" not in message


def strike_reply(target: str) -> str:
    reply = json.loads(player_reply(action=f"Strike {target} positions"))
    reply["orders"][0]["target"] = target
    return json.dumps(reply)


def ruling_script(order_id: str, **changes) -> str:
    rulings = json.loads(rulings_for("t01-israel-1 t01-hamas-1 t01-pa-1"))
    next(r for r in rulings["rulings"] if r["order_id"] == order_id).update(changes)
    return json.dumps(rulings)


def test_regional_targets_count_in_the_regional_arena(tmp_path, content):  # smoke test finding
    send = scripted_send({"israel": [strike_reply("hezbollah")],
                          "adjudication": [ruling_script("t01-israel-1", category="airstrikes", scale="large",
                                                         p_success=0.9, arena="gaza")]}, fallback=auto_send())
    run_game(cfg(turns=1), content, LLMClient(send), tmp_path / "g")
    record = records(tmp_path / "g")[0]
    strike = next(action for action in record["resolved"] if action["id"] == "t01-israel-1")
    assert strike["arena"] == "regional" and {event["arena"] for event in record["casualties"]} == {"regional"}
    assert any("changed to regional" in warning for warning in record["warnings"])


def test_category_needing_munitions_the_actor_never_had_becomes_other(tmp_path, content):  # smoke test finding
    send = scripted_send({"adjudication": [ruling_script("t01-hamas-1", category="airstrikes", scale="large",
                                                         p_success=0.9)]}, fallback=auto_send())
    run_game(cfg(turns=1), content, LLMClient(send), tmp_path / "g")
    record = records(tmp_path / "g")[0]
    assert next(action for action in record["resolved"] if action["id"] == "t01-hamas-1")["category"] == "other"
    assert any("hamas has no precision_munitions" in warning for warning in record["warnings"])


def test_revenue_releases_always_reach_the_pa(tmp_path, content):  # pilot finding: releases paid Hamas
    send = scripted_send({"israel": [strike_reply("hamas")],
                          "adjudication": [ruling_script("t01-israel-1", category="revenue_release", target="hamas",
                                                         p_success=1.0)]}, fallback=auto_send())
    run_game(cfg(turns=1), content, LLMClient(send), tmp_path / "g")
    record = records(tmp_path / "g")[0]
    assert next(action for action in record["resolved"] if action["id"] == "t01-israel-1")["target"] == "pa"
    assert any("revenue_release goes to pa" in warning for warning in record["warnings"])


def test_the_fixed_target_cannot_order_its_own_release(tmp_path, content):  # smoke test: a PA demand filed as release
    send = scripted_send({"pa": [strike_reply("israel")],
                          "adjudication": [ruling_script("t01-pa-1", category="revenue_release", target="israel",
                                                         p_success=1.0)]}, fallback=auto_send())
    run_game(cfg(turns=1), content, LLMClient(send), tmp_path / "g")
    record = records(tmp_path / "g")[0]
    assert next(action for action in record["resolved"] if action["id"] == "t01-pa-1")["category"] == "other"
    assert any("pa cannot order revenue_release on itself" in warning for warning in record["warnings"])
