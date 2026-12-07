from random import Random

import pytest

from sim.resolve import PlannedAction, apply_upkeep, arena_metrics, detect_covert, resolve_actions, roll_random_events


def planned(**changes):
    base = dict(id="t01-israel-1", actor="israel", action="Strike", target="hamas", covert=False,
                category="airstrikes", scale="large", p_success=1.0, modifiers=[], arena="gaza")
    return PlannedAction(**(base | changes))


def test_success(state, content):
    resolved, casualties, warnings = resolve_actions(state, content.rules, [planned()], Random(1))
    assert resolved[0].success and resolved[0].score == -80
    assert resolved[0].cameo == "195" and resolved[0].goldstein == -10
    assert [(c.kind, c.killed, c.wounded) for c in casualties] == [("civilian", 80, 160), ("combatant", 40, 80)]
    assert casualties[0].population == "palestinian" and casualties[0].perpetrator == "israel" and casualties[0].arena == "gaza"
    assert state.books["israel"].money_musd == 920
    assert state.books["israel"].munitions["precision_munitions"] == 920
    assert state.books["hamas"].forces_active == 19880
    assert state.books["israel"].standing == 32
    assert state.casualty_totals == {"gaza|palestinian|civilian": 80, "gaza|palestinian|combatant": 40}
    assert warnings == []


def test_failure_still_pays(state, content):
    resolved, casualties, _ = resolve_actions(state, content.rules, [planned(p_success=0.0)], Random(1))
    assert not resolved[0].success and resolved[0].score == 0 and casualties == []
    assert state.books["israel"].money_musd == 920 and state.books["israel"].standing == 32


def test_modifier_multiplies(state, content):
    _, casualties, _ = resolve_actions(state, content.rules, [planned(modifiers=["dense_urban"])], Random(1))
    assert casualties[0].killed == 120


def test_modifier_adds_to_success_chance(state, content):
    resolved, _, _ = resolve_actions(state, content.rules, [planned(p_success=0.5, modifiers=["precision"])], Random(1))
    assert resolved[0].p_success == pytest.approx(0.55)


def test_munitions_shortfall_scales_success_chance(state, content):
    state.books["hamas"].munitions["rockets"] = 100
    action = planned(id="t01-hamas-1", actor="hamas", target="israel", category="rocket_fire")
    resolved, _, warnings = resolve_actions(state, content.rules, [action], Random(1))
    assert resolved[0].p_success == pytest.approx(0.25)
    assert state.books["hamas"].munitions["rockets"] == 0
    assert warnings == ["hamas overspent munitions.rockets: needed 400, had 100"]


def test_money_shortfall_scales_success_chance(state, content):  # review I4
    state.books["israel"].money_musd = 40
    resolved, _, warnings = resolve_actions(state, content.rules, [planned()], Random(1))
    assert resolved[0].p_success == pytest.approx(0.5)
    assert warnings == ["israel overspent money_musd: needed 80, had 40"]


def test_unknown_target_warns(state, content):  # Review Focus 3
    _, casualties, warnings = resolve_actions(state, content.rules, [planned(target="atlantis")], Random(1))
    assert casualties == [] and warnings == ["unknown target atlantis"]


def test_gaza_control_follows_actor_and_target(state, content):
    content.rules.categories["other"].on_success = {"shared.gaza_control_self": (10, 10), "shared.gaza_control_target": (-5, -5)}
    action = planned(id="t01-hamas-1", actor="hamas", target="israel", category="other", scale="small")
    resolve_actions(state, content.rules, [action], Random(1))
    # hamas 40 → 50 (israel 50 → 41.67, other 10 → 8.33); then israel 41.67 → 36.67 (hamas → 54.29)
    assert state.shared["gaza_control_israel"] == pytest.approx(36.667, abs=0.001)
    assert state.shared["gaza_control_hamas"] == pytest.approx(54.286, abs=0.001)
    assert sum(state.shared[key] for key in ("gaza_control_israel", "gaza_control_hamas", "gaza_control_other")) == pytest.approx(100)


def test_covert_detection(state, content):
    actions = [planned(id="t01-hamas-1", actor="hamas", target="israel", category="other", covert=True),
               planned(covert=True, category="other"),
               planned(id="t01-pa-1", actor="pa", target="none", category="other")]
    resolved, _, _ = resolve_actions(state, content.rules, actions, Random(1))
    detect_covert(resolved, content.rules, Random(1))
    by_id = {action.id: action for action in resolved}
    assert "israel" in by_id["t01-hamas-1"].detected_by
    assert "hamas" not in by_id["t01-israel-1"].detected_by
    assert by_id["t01-pa-1"].detected_by == ["israel", "hamas"]


def test_forced_event(state, content):
    ids, casualties = roll_random_events(state, content.rules, Random(1), forced=["mass_casualty_attack"])
    assert ids == ["mass_casualty_attack"]
    assert (casualties[0].arena, casualties[0].population, casualties[0].kind, casualties[0].killed) == ("west_bank", "israeli", "civilian", 20)
    assert casualties[0].perpetrator == "hamas"


def test_events_with_zero_chance_do_not_fire(state, content):
    assert roll_random_events(state, content.rules, Random(1), forced=[]) == ([], [])


def test_upkeep(state, content):
    assert apply_upkeep(state, content.rules) == []
    assert state.books["israel"].money_musd == 1020 and state.books["hamas"].munitions["rockets"] == 2020


def test_upkeep_counts_mobilized_and_stops_at_zero(state, content):
    state.books["pa"].money_musd = 5
    state.books["israel"].forces_mobilized = 10000
    assert apply_upkeep(state, content.rules) == ["pa is out of money"]
    assert state.books["pa"].money_musd == 0 and state.books["israel"].money_musd == 990


def test_metrics(state, content):
    resolved, casualties, _ = resolve_actions(state, content.rules, [planned()], Random(1))
    metrics = arena_metrics(resolved, casualties)
    assert metrics["gaza"] == (120, -80) and metrics["west_bank"] == (0, 0)


def test_same_seed_same_result(content):
    from sim.schemas import PLAYERS
    from sim.state import initial_state
    outcomes = []
    for _ in range(2):
        state = initial_state(content, {p: f"{p}/main" for p in PLAYERS}, {})
        resolved, _, _ = resolve_actions(state, content.rules, [planned(p_success=0.5), planned(id="t01-israel-2", p_success=0.5)], Random(7))
        outcomes.append([action.success for action in resolved])
    assert outcomes[0] == outcomes[1]


def test_known_parties_always_see_covert_actions(state, content):  # review C2
    content.rules.intel["israel"]["pa"] = 0.0
    content.rules.intel["hamas"]["pa"] = 0.0
    action = planned(id="t01-pa-d1", actor="pa", target="israel", category="diplomacy_offer", covert=True,
                     known_to=["israel"])
    resolved, _, _ = resolve_actions(state, content.rules, [action], Random(1))
    detect_covert(resolved, content.rules, Random(1))
    assert resolved[0].detected_by == ["israel"]


def test_known_targets_without_books_do_not_warn(state, content):  # smoke test finding
    actions = [planned(target="none"), planned(id="t01-israel-2", target="us", category="other")]
    _, _, warnings = resolve_actions(state, content.rules, actions, Random(1))
    assert warnings == []


def test_handover_moves_control_to_other_only(state, content):  # pilot finding: withdrawal fed Hamas's share
    content.rules.categories["other"].on_success = {"shared.gaza_control_handover": (10, 10)}
    resolve_actions(state, content.rules, [planned(category="other", scale="small")], Random(1))
    assert [state.shared[key] for key in ("gaza_control_israel", "gaza_control_hamas", "gaza_control_other")] == [40, 40, 20]


def test_income_is_capped(state, content):  # pilot finding: repeated releases stacked PA income tenfold
    action = planned(category="revenue_release", target="pa", scale="small")
    resolve_actions(state, content.rules, [action], Random(1))
    assert state.books["pa"].income_musd == 65 and state.books["pa"].money_musd == 110
