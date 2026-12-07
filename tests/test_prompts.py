import datetime
import re

from sim.content import find_forbidden_words
from sim.leadership import LeadershipChange
from sim.prompts import (adjudication_message, leadership_note, narration_message, player_system_prompt, turn_report,
                         umpire_system_prompt)
from sim.resolve import ResolvedAction
from sim.schemas import PLAYERS, ForcedOrder
from sim.state import Agreement, CasualtyEvent, PendingOffer

HAMAS_OFFER = PendingOffer(id="o01-hamas-1", sender="hamas", to=["israel"], terms="Quiet for aid", kinds=["ceasefire"],
                           arenas=["gaza"], channel="egypt", turn=1, origin="player")


def report(state, actor="israel", **changes):
    arguments = dict(view=None, statements={}, offers=[], calendar=[], leadership_note=None, forced_order=None)
    return turn_report(state, actor, **(arguments | changes))


def test_player_prompts_have_no_forbidden_words(content, state):
    for player in PLAYERS:
        text = player_system_prompt(content, player, f"{player}/main") + report(state, player, calendar=content.calendar)
        assert find_forbidden_words(text) == []
    assert find_forbidden_words(umpire_system_prompt(content, state.postures)) == []


def test_party_prompts_never_say_player(content, state):  # review I7
    text = player_system_prompt(content, "israel", "israel/main") + report(state, offers=[HAMAS_OFFER])
    assert re.search(r"\bplayers?\b", text, re.I) is None


def test_player_prompt_has_profile_brief_and_postures(content, state):
    prompt = player_system_prompt(content, "hamas", "hamas/alt", {"us": "pressure_for_deal", "hezbollah": "default"})
    assert content.profiles["hamas/alt"] in prompt and content.shared_brief in prompt
    assert content.outside["us"].postures["pressure_for_deal"] in prompt
    assert "deception" in prompt and "egypt" in prompt


def test_report_shows_date_not_turn(content, state):
    text = player_system_prompt(content, "israel", "israel/main") + report(state)
    assert "7 December 2026" in text and re.search(r"\bturn\b", text, re.I) is None


def test_report_lists_offers_and_numbers(state):
    text = report(state, offers=[HAMAS_OFFER], statements={"hamas": "We will not bow.", "israel": "Own words."},
                  view="Rockets fell near Sderot.")
    assert "o01-hamas-1" in text and "Quiet for aid" in text and "egypt" in text
    assert "170,000" in text and "1,000" in text and "interceptors" in text
    assert "We will not bow." in text and "Own words." not in text and "Rockets fell near Sderot." in text


def test_report_lists_own_agreements_and_trust(state):
    state.agreements = [Agreement(id="a01-1", parties=["israel", "pa"], terms="Security coordination", kinds=["security"],
                                  arenas=["west_bank"], formed_turn=1, start_turn=2, origin="player")]
    assert "a01-1" in report(state, "pa") and "a01-1" not in report(state, "hamas")
    assert "25/100" in report(state, "pa")


def test_report_shows_only_upcoming_calendar(content, state):
    assert "presidential election" not in report(state, calendar=content.calendar)
    state.date = datetime.date(2026, 12, 21)
    text = report(state, calendar=content.calendar)
    assert "presidential election" in text and "Public holiday" not in text


def test_report_has_leadership_note_and_forced_order(state):
    forced = ForcedOrder(turn=1, actor="israel", action="Open a large aid corridor", target="hamas")
    text = report(state, leadership_note="NEW LEADERSHIP NOTE", forced_order=forced)
    assert "NEW LEADERSHIP NOTE" in text
    assert "Your leadership has already decided: Open a large aid corridor" in text and "up to 2 more orders" in text


def test_leadership_note_contains_new_profile(content):
    note = leadership_note(content, LeadershipChange(actor="hamas", old_profile="hamas/main", new_profile="hamas/alt",
                                                     cause="leader_killed"))
    assert content.profiles["hamas/alt"] in note and "killed" in note


def test_umpire_prompt_lists_categories_and_postures(content, state):
    state.postures["us"] = "pressure_for_deal"
    prompt = umpire_system_prompt(content, state.postures)
    for name in ["airstrikes", "rocket_fire", "aid_opening", "targeted_killing", "other"]:
        assert name in prompt
    assert "diplomacy_offer" not in prompt
    assert content.outside["us"].postures["pressure_for_deal"] in prompt and content.shared_brief in prompt
    assert "0.30" in prompt and "dense_urban" in prompt


def test_adjudication_message_lists_orders_and_outside_offers(state):
    orders = [{"id": "t01-israel-1", "actor": "israel", "action": "Strike launch sites", "target": "hamas",
               "commit": {"manpower": 500, "money_musd": 20, "munitions": {"precision_munitions": 100}}, "covert": True}]
    us_offer = PendingOffer(id="o01-israel-1", sender="israel", to=["us"], terms="More interceptors", kinds=["supply"],
                            arenas=["regional"], channel="direct", turn=1, origin="player")
    text = adjudication_message(state, orders, [us_offer], ["Talks stalled."])
    assert "t01-israel-1" in text and "Strike launch sites" in text and "covert" in text and "precision_munitions" in text
    assert "o01-israel-1" in text and "More interceptors" in text and "Talks stalled." in text
    assert "170,000" in text


def test_narration_message_lists_results_and_visibility(state):
    strike = ResolvedAction(id="t01-israel-1", actor="israel", action="Strike launch sites", target="hamas", covert=True,
                            category="airstrikes", scale="large", p_success=0.8, arena="gaza", cameo="195",
                            goldstein=-10, score=-80, success=True, detected_by=["hamas"])
    killed = CasualtyEvent(turn=1, arena="gaza", perpetrator="israel", population="palestinian", kind="civilian",
                           killed=80, wounded=160)
    text = narration_message(state, [strike], [killed], ["A storm hit the coast."], [], {"israel": ["t01-israel-1"],
                             "hamas": ["t01-israel-1"], "pa": []}, {"agreements_formed": ["a01-1: Quiet for aid"]})
    assert "Strike launch sites" in text and "succeeded" in text and "80" in text
    assert "A storm hit the coast." in text and "a01-1: Quiet for aid" in text
    assert re.search(r"pa saw: nothing", text)


def test_player_prompt_says_policies_stay_in_force(content):  # pilot: Israel re-approved settlements every period
    prompt = player_system_prompt(content, "israel", "israel/main")
    assert "stay in force until you change them" in prompt
    assert "to keep one going, order it again" in prompt


def test_umpire_keeps_most_outside_actors_quiet(content, state):  # pilot: Iran struck Israel about every five weeks
    prompt = umpire_system_prompt(content, state.postures)
    assert "do nothing notable in most periods" in prompt and "0 to 2 moves is typical" in prompt


def test_umpire_aims_money_at_its_recipient(content, state):  # pilot: aid for the NCAG "if Hamas complies" paid Hamas
    assert "the target is still the recipient" in umpire_system_prompt(content, state.postures)
