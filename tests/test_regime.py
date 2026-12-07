from sim.regime import agreement_holding, game_outcome, headline, label, summarize_turn, violated_in
from sim.schemas import ARENAS
from sim.state import Agreement


def run_turns(state, rules, gaza_fatalities):
    for turn, killed in enumerate(gaza_fatalities, start=1):
        state.turn = turn
        summarize_turn(state, rules, {arena: (killed if arena == "gaza" else 0, 0.0) for arena in ARENAS})


def governance_deal(**changes):
    base = dict(id="a01-1", parties=["israel", "pa"], terms="Joint administration", kinds=["governance"],
                arenas=["gaza"], formed_turn=0, start_turn=1, origin="player")
    return Agreement(**(base | changes))


def test_label_levels(content):
    thresholds = content.rules.thresholds["gaza"]
    assert label([600, 600, 600], thresholds, False, False) == "major_war"
    assert label([60, 40, 60], thresholds, False, False) == "armed_conflict"
    assert label([0, 0, 0], thresholds, False, True) == "unstable_calm"
    assert label([4, 6, 6], thresholds, True, False) == "unstable_calm"
    assert label([0, 0, 0], thresholds, True, False) == "agreement"
    assert label([0, 0, 0], thresholds, False, False) == "stable_calm"


def test_ceasefire_alone_is_not_agreement(state):
    state.agreements = [governance_deal(kinds=["ceasefire"])]
    assert not agreement_holding(state, "gaza", 1, 3)
    state.agreements = [governance_deal()]
    assert agreement_holding(state, "gaza", 1, 3) and not agreement_holding(state, "west_bank", 1, 3)
    state.agreements = [governance_deal(start_turn=2)]
    assert not agreement_holding(state, "gaza", 1, 3)
    state.agreements = [governance_deal(violations=[2])]
    assert not agreement_holding(state, "gaza", 1, 3) and violated_in(state, "gaza", 1, 3)
    assert not violated_in(state, "gaza", 3, 5)


def test_headline_ignores_other_arenas():
    assert headline({"gaza": "stable_calm", "west_bank": "armed_conflict",
                     "intra_palestinian": "major_war", "regional": "major_war"}) == "armed_conflict"


def test_window_is_last_three_turns(state, content):
    run_turns(state, content.rules, [600, 0, 0, 0])
    assert [summary.arenas["gaza"].regime for summary in state.history] == [
        "major_war", "armed_conflict", "armed_conflict", "stable_calm"]
    assert state.history[-1].turn == 4 and state.history[-1].arenas["gaza"].fatalities == 0


def test_agreement_regime_in_summary(state, content):
    state.agreements = [governance_deal()]
    run_turns(state, content.rules, [0, 0, 0])
    assert state.history[-1].arenas["gaza"].regime == "agreement"
    assert state.history[-1].headline == "stable_calm"


def test_game_outcome(state, content):
    # gaza per turn: stable, stable, armed, armed, major, armed, armed, stable
    run_turns(state, content.rules, [0, 0, 600, 600, 600, 0, 0, 0])
    outcome = game_outcome(state, content.rules)
    assert outcome["gaza"] == {"final": "armed_conflict", "worst": "major_war", "changes": 4}
    assert outcome["west_bank"] == {"final": "stable_calm", "worst": "stable_calm", "changes": 0}
    assert outcome["headline"] == outcome["gaza"]
