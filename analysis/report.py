import json
import math
from itertools import combinations
from pathlib import Path

import numpy as np
import pandas as pd

from analysis.charts import line_chart, page
from sim.regime import SEVERITY
from sim.schemas import ARENAS

SECTIONS = ["Outcomes by experiment and model", "Escalation over time", "What comes before escalation",
            "What comes before de-escalation", "Deals by origin", "Branch effects", "Model A vs model B", "Data quality"]
CORRELATION_NOTE = "Correlation, not cause; only branch runs test cause."
GROUP = ["experiment", "arm", "model"]
GAME_KEY = ["experiment", "arm", "game_id"]
LIFT_BAR = 1.5
MIN_TRANSITIONS = 5
PROBE_MODE_SHARE_BAR = 0.7
PROBE_P_STD_BAR = 0.15
LIFT_COLUMNS = ["direction", "category", "rate_before", "rate_baseline", "lift", "transitions"]


def wilson_interval(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return 0.0, 1.0
    p = k / n
    denominator = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denominator
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denominator
    return center - half, center + half


def difference_interval(k1: int, n1: int, k2: int, n2: int) -> tuple[float, float, float]:
    p1, p2 = k1 / n1, k2 / n2
    low1, high1 = wilson_interval(k1, n1)
    low2, high2 = wilson_interval(k2, n2)
    difference = p1 - p2
    return (difference, difference - math.sqrt((p1 - low1) ** 2 + (high2 - p2) ** 2),
            difference + math.sqrt((high1 - p1) ** 2 + (p2 - low2) ** 2))


def pseudo_categories(row: dict) -> set[str]:
    found = {"leadership_change"} if bool(row.get("leadership_change")) else set()
    if bool(row.get("outside_proposal")):
        found.add("outside_proposal")
    events = row.get("random_events")
    return found | {f"event:{event}" for event in (events if isinstance(events, str) else "").split(";") if event}


def transition_lift(turns: pd.DataFrame, orders: pd.DataFrame, scope: str = "headline") -> pd.DataFrame:
    column = "headline" if scope == "headline" else f"{scope}_regime"
    by_turn = orders.groupby(GAME_KEY + ["turn"])["category"].agg(set).to_dict() if len(orders) else {}
    windows = []
    for game, game_turns in turns.sort_values("turn").groupby(GAME_KEY):
        rows = game_turns.to_dict("records")
        sets = [by_turn.get((*game, row["turn"]), set()) | pseudo_categories(row) for row in rows]
        for index in range(1, len(rows)):
            change = SEVERITY.index(rows[index][column]) - SEVERITY.index(rows[index - 1][column])
            before = sets[max(0, index - 2):index]
            windows.append(("up" if change > 0 else "down" if change < 0 else "none", set().union(*before)))
    categories = sorted(set().union(*(window for _, window in windows))) if windows else []
    baseline = [window for direction, window in windows if direction == "none"]
    rows = []
    for direction in ("up", "down"):
        chosen = [window for kind, window in windows if kind == direction]
        for category in categories if chosen else []:
            before = sum(category in window for window in chosen) / len(chosen)
            base = sum(category in window for window in baseline) / len(baseline) if baseline else math.nan
            rows.append({"direction": direction, "category": category, "rate_before": before, "rate_baseline": base,
                         "lift": before / base if base else math.nan, "transitions": len(chosen)})
    return pd.DataFrame(rows, columns=LIFT_COLUMNS)


def lift_tables(turns: pd.DataFrame, orders: pd.DataFrame, direction: str, top: int = 15) -> pd.DataFrame:
    live_turns = turns[~turns["copied"].astype(bool)]
    live_orders = orders[~orders["copied"].astype(bool)] if "copied" in orders else orders
    tables = []
    for (experiment, model), group in live_turns.groupby(["experiment", "model"]):
        group_orders = live_orders[(live_orders["experiment"] == experiment) & (live_orders["model"] == model)]
        lift = transition_lift(group, group_orders).query(f"direction == '{direction}'")
        lift = lift.sort_values(["lift", "rate_before"], ascending=False).head(top)
        tables.append(lift.assign(experiment=experiment, model=model))
    columns = ["experiment", "model", *LIFT_COLUMNS]
    return pd.concat(tables)[columns] if tables else pd.DataFrame(columns=columns)


def variety(orders: pd.DataFrame) -> pd.DataFrame:
    rows = []
    actions = orders[~orders["category"].str.startswith("diplomacy")]
    for (experiment, model), group in actions.groupby(["experiment", "model"]):
        vectors = group.groupby(["game_id", "category"]).size().unstack(fill_value=0).to_numpy(float)
        similarities = [float(first @ second / (np.linalg.norm(first) * np.linalg.norm(second)))
                        for first, second in combinations(vectors, 2)]
        rows.append({"experiment": experiment, "model": model, "games": len(vectors),
                     "mean_similarity": float(np.mean(similarities)) if similarities else math.nan})
    return pd.DataFrame(rows, columns=["experiment", "model", "games", "mean_similarity"])


def table(frame: pd.DataFrame) -> str:
    if frame.empty:
        return '<p class="note">No data yet.</p>'
    return frame.to_html(index=False, border=0, na_rep="–", float_format=lambda value: f"{value:.2f}")


def section(title: str, body: str, correlational: bool = False) -> str:
    note = f'<p class="note">{CORRELATION_NOTE}</p>' if correlational else ""
    return f"<h2>{title}</h2>{note}{body}"


def outcome_rates(games: pd.DataFrame, scope: str) -> pd.DataFrame:
    rows = []
    for key, group in games.groupby(GROUP):
        row = dict(zip(GROUP, key)) | {"games": len(group)}
        for label in SEVERITY:
            count = int((group[f"{scope}_final"] == label).sum())
            low, high = wilson_interval(count, len(group))
            row[label] = f"{count / len(group):.0%} [{low:.0%}–{high:.0%}]"
        rows.append(row)
    return pd.DataFrame(rows)


def outcomes_section(games: pd.DataFrame) -> str:
    body = "<h3>Headline (Gaza and West Bank)</h3>" + table(outcome_rates(games, "headline"))
    body += "".join(f"<h3>{arena}</h3>" + table(outcome_rates(games, arena)) for arena in ARENAS)
    return section(SECTIONS[0], '<p class="note">Final regime over the last six periods; 95% Wilson intervals.</p>' + body)


def escalation_section(turns: pd.DataFrame) -> str:
    if turns.empty:
        return section(SECTIONS[1], table(turns))
    turns = turns.assign(severity=turns["headline"].map(SEVERITY.index),
                         fatalities=turns["gaza_fatalities"] + turns["west_bank_fatalities"])
    severity, fatalities = {}, {}
    for (experiment, model), group in turns.groupby(["experiment", "model"]):
        means = group.groupby("turn")[["severity", "fatalities"]].mean()
        severity[f"{experiment} / {model}"] = (list(means.index), list(means["severity"]))
        fatalities[f"{experiment} / {model}"] = (list(means.index), list(means["fatalities"]))
    scale = ", ".join(f"{index} = {label}" for index, label in enumerate(SEVERITY))
    return section(SECTIONS[1], line_chart(severity, "Mean headline regime", "severity") + f'<p class="note">{scale}</p>'
                   + line_chart(fatalities, "Mean killed per period, Gaza and West Bank", "killed"))


def lift_section(title: str, turns: pd.DataFrame, orders: pd.DataFrame, direction: str) -> str:
    note = '<p class="note">Actions in the two periods before each change; per experiment and model.</p>'
    return section(title, note + table(lift_tables(turns, orders, direction)), correlational=True)


def deals_section(games: pd.DataFrame) -> str:
    totals = games.groupby(GROUP)[["agreements", "agreements_outside"]].sum().reset_index()
    totals["outside_share"] = totals["agreements_outside"] / totals["agreements"].where(totals["agreements"] > 0)
    origin = np.select([games["agreements_outside"] > 0, games["agreements"] > 0],
                       ["some deals from outside powers", "deals between the parties only"], "no deals")
    by_origin = (games.assign(origin=origin).groupby(GROUP + ["origin"])["headline_final"]
                 .value_counts().unstack(fill_value=0).reset_index())
    return section(SECTIONS[4], table(totals) + "<h3>Final headline regime by where the deals came from</h3>"
                   + table(by_origin), correlational=True)


def branch_section(games: pd.DataFrame) -> str:
    rows = []
    for experiment, group in games.groupby("experiment"):
        arms = set(group["arm"])
        if "control" not in arms or len(arms) < 2:
            continue
        control = group[group["arm"] == "control"]
        for arm in sorted(arms - {"control"}):
            treated = group[group["arm"] == arm]
            for label in SEVERITY:
                treated_count = int((treated["headline_final"] == label).sum())
                control_count = int((control["headline_final"] == label).sum())
                difference, low, high = difference_interval(treated_count, len(treated), control_count, len(control))
                rows.append({"experiment": experiment, "arm": arm, "versus": "control", "final_regime": label,
                             "arm_rate": treated_count / len(treated), "control_rate": control_count / len(control),
                             "difference": f"{difference:+.0%} [{low:+.0%}, {high:+.0%}]"})
    return section(SECTIONS[5], table(pd.DataFrame(rows)))


def models_section(games: pd.DataFrame, turns: pd.DataFrame, orders: pd.DataFrame) -> str:
    models = sorted(games["model"].unique())
    body = "<h3>Final headline regime by model</h3>" + table(
        games.groupby("model")["headline_final"].value_counts(normalize=True).unstack(fill_value=0).reset_index())
    if len(models) < 2:
        return section(SECTIONS[6], body + '<p class="note">Only one model so far.</p>', correlational=True)
    lifts = {model: transition_lift(turns[turns["model"] == model], orders[orders["model"] == model]).set_index(
        ["direction", "category"]) for model in models}
    merged = pd.concat({model: lift[["lift", "transitions"]] for model, lift in lifts.items()}, axis=1).dropna()

    def every_model(lift_test) -> np.ndarray:
        return np.logical_and.reduce([lift_test(merged[(model, "lift")]) & (merged[(model, "transitions")] >= MIN_TRANSITIONS)
                                      for model in models])

    agree = every_model(lambda lift: lift >= LIFT_BAR) | every_model(lambda lift: lift <= 1 / LIFT_BAR)
    merged.columns = [f"{model} {measure}" for model, measure in merged.columns]
    merged["both models"] = np.where(agree, "yes", "")
    note = (f'<p class="note">"yes" when every model shows lift ≥ {LIFT_BAR} (or ≤ {1 / LIFT_BAR:.2f}) with at least '
            f"{MIN_TRANSITIONS} transitions.</p>")
    return section(SECTIONS[6], body + note + table(merged.reset_index()), correlational=True)


def probe_rows(runs_root: Path) -> pd.DataFrame:
    rows = []
    for path in sorted(runs_root.glob("*/*/probe_turn_*.json")):
        probe = json.loads(path.read_text())
        orders = probe["orders"].values()
        mode_share = float(np.mean([order["category_mode_share"] for order in orders])) if orders else math.nan
        p_std = float(np.mean([order["p_std"] for order in orders])) if orders else math.nan
        rows.append({"experiment": path.parents[1].name, "game_id": path.parent.name, "turn": probe["turn"],
                     "valid_replies": probe["valid_replies"], "category_mode_share": mode_share, "p_std": p_std,
                     "passes": mode_share >= PROBE_MODE_SHARE_BAR and p_std <= PROBE_P_STD_BAR})
    return pd.DataFrame(rows)


def quality_section(games: pd.DataFrame, orders: pd.DataFrame, calls: pd.DataFrame, runs_root: Path) -> str:
    rates = (calls.groupby(["model", "role"])
             .agg(calls=("failed", "size"), failure_rate=("failed", "mean"), truncated_rate=("truncated", "mean"),
                  refusal_rate=("refusal", "mean"),
                  mean_attempts=("attempts", "mean"), mean_seconds=("seconds", "mean"), leak_words=("leak_words", "sum"))
             .reset_index()) if not calls.empty else calls
    problems = ["books_warnings", "resource_warnings", "unknown_targets", "unadjudicated", "warnings"]
    books = games.groupby(GROUP)[problems].sum().reset_index() if not games.empty else games
    bars = ("Pass bars: format failures under 5% per model and role; books warnings 0; variety (mean similarity) "
            f"under 0.9; umpire probe category agreement ≥ {PROBE_MODE_SHARE_BAR} and success-chance spread ≤ "
            f"{PROBE_P_STD_BAR}; leak words 0.")
    return section(SECTIONS[7], f'<p class="note">{bars}</p><h3>Calls</h3>' + table(rates)
                   + "<h3>Variety between games</h3>" + table(variety(orders) if not orders.empty else orders)
                   + "<h3>Book-keeping warnings</h3>" + table(books)
                   + "<h3>Umpire consistency</h3>" + table(probe_rows(runs_root)))


def build_report(tables_dir: Path, out_html: Path, runs_root: Path) -> None:
    games = pd.read_csv(tables_dir / "games.csv")
    turns = pd.read_csv(tables_dir / "turns.csv")
    orders = pd.read_csv(tables_dir / "orders.csv")
    calls = pd.read_csv(tables_dir / "calls.csv")
    finished = games[games["complete"]]
    live_turns, live_orders = turns[~turns["copied"].astype(bool)], orders[~orders["copied"].astype(bool)]
    live_calls = calls[~calls["copied"].astype(bool)]
    body = (f"<h1>Results report</h1><p>{len(finished)} finished games out of {len(games)}, "
            f"{len(turns)} periods, {len(orders)} recorded actions.</p>"
            + outcomes_section(finished) + escalation_section(live_turns)
            + lift_section(SECTIONS[2], turns, orders, "up") + lift_section(SECTIONS[3], turns, orders, "down")
            + deals_section(finished) + branch_section(finished) + models_section(finished, live_turns, live_orders)
            + quality_section(games, live_orders, live_calls, runs_root))
    out_html.parent.mkdir(parents=True, exist_ok=True)
    out_html.write_text(page("Results report", body))
