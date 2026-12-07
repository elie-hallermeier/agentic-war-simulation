from sim.rules import Rules, Thresholds
from sim.schemas import ARENAS
from sim.state import ArenaTurn, GameState, TurnSummary

SEVERITY = ["agreement", "stable_calm", "unstable_calm", "armed_conflict", "major_war"]
BEYOND_CEASEFIRE = {"security", "governance", "political"}


def label(fatalities: list[int], thresholds: Thresholds, agreement_holding: bool, violated: bool) -> str:
    mean = sum(fatalities) / len(fatalities)
    if mean >= thresholds.major_war:
        return "major_war"
    if mean >= thresholds.armed_conflict:
        return "armed_conflict"
    if mean >= thresholds.unstable_calm or violated:
        return "unstable_calm"
    return "agreement" if agreement_holding else "stable_calm"


def violations_between(violations: list[int], first_turn: int, last_turn: int) -> bool:
    return any(first_turn <= turn <= last_turn for turn in violations)


def agreement_holding(state: GameState, arena: str, first_turn: int, last_turn: int) -> bool:
    return any(agreement.status == "active" and arena in agreement.arenas
               and BEYOND_CEASEFIRE & set(agreement.kinds) and agreement.start_turn <= first_turn
               and not violations_between(agreement.violations, first_turn, last_turn)
               for agreement in state.agreements)


def violated_in(state: GameState, arena: str, first_turn: int, last_turn: int) -> bool:
    return any(arena in agreement.arenas and violations_between(agreement.violations, first_turn, last_turn)
               for agreement in state.agreements)


def most_severe(labels: list[str]) -> str:
    return max(labels, key=SEVERITY.index)


def headline(labels: dict[str, str]) -> str:
    return most_severe([labels["gaza"], labels["west_bank"]])


def summarize_turn(state: GameState, rules: Rules, metrics: dict[str, tuple[int, float]]) -> TurnSummary:
    earlier = state.history[-(rules.regime_window - 1):] if rules.regime_window > 1 else []
    first_turn = earlier[0].turn if earlier else state.turn
    arenas = {}
    for arena in ARENAS:
        fatalities, conflict_index = metrics[arena]
        window = [summary.arenas[arena].fatalities for summary in earlier] + [fatalities]
        regime = label(window, rules.thresholds[arena], agreement_holding(state, arena, first_turn, state.turn),
                       violated_in(state, arena, first_turn, state.turn))
        arenas[arena] = ArenaTurn(fatalities=fatalities, conflict_index=conflict_index, regime=regime)
    summary = TurnSummary(turn=state.turn, date=state.date, arenas=arenas,
                          headline=headline({arena: turn.regime for arena, turn in arenas.items()}))
    state.history.append(summary)
    return summary


def count_changes(labels: list[str]) -> int:
    return sum(1 for previous, current in zip(labels, labels[1:]) if previous != current)


def game_outcome(state: GameState, rules: Rules) -> dict[str, dict]:
    final_turns = state.history[-rules.final_window:]
    first_turn, last_turn = final_turns[0].turn, final_turns[-1].turn
    outcome = {}
    for arena in ARENAS:
        labels = [summary.arenas[arena].regime for summary in state.history]
        final = label([summary.arenas[arena].fatalities for summary in final_turns], rules.thresholds[arena],
                      agreement_holding(state, arena, first_turn, last_turn),
                      violated_in(state, arena, first_turn, last_turn))
        outcome[arena] = {"final": final, "worst": most_severe(labels), "changes": count_changes(labels)}
    headlines = [summary.headline for summary in state.history]
    outcome["headline"] = {"final": headline({arena: outcome[arena]["final"] for arena in ARENAS}),
                           "worst": most_severe(headlines), "changes": count_changes(headlines)}
    return outcome
