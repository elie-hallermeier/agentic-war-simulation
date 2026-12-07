import pandas as pd
import pytest

from analysis.__main__ import main
from analysis.reader import build_game_page
from analysis.report import (SECTIONS, build_report, difference_interval, lift_tables, transition_lift, variety,
                             wilson_interval)
from analysis.tables import build_tables
from sim.batch import Branch, Experiment, run_experiment
from sim.llm import LLMClient
from sim.schemas import PLAYERS
from tests.fakes import auto_send

GAME = {"experiment": "e", "arm": "main", "game_id": "game-0001", "model": "m"}


def toy_turns(labels, leadership_turns=()):
    return pd.DataFrame([GAME | {"turn": turn, "headline": label, "leadership_change": turn in leadership_turns,
                                 "random_events": "", "outside_proposal": False}
                         for turn, label in enumerate(labels, start=1)])


def toy_orders(by_turn, every_turn, turns=6):
    rows = [GAME | {"turn": turn, "category": category} for turn in range(1, turns + 1) for category in every_turn]
    rows += [GAME | {"turn": turn, "category": category} for turn, categories in by_turn.items() for category in categories]
    return pd.DataFrame(rows)


def test_wilson():
    low, high = wilson_interval(15, 30)
    assert low == pytest.approx(0.332, abs=0.005) and high == pytest.approx(0.668, abs=0.005)
    assert wilson_interval(0, 0) == (0.0, 1.0)


def test_difference_interval():
    difference, low, high = difference_interval(20, 30, 10, 30)
    assert difference == pytest.approx(1 / 3) and 0 < low < difference < high


def test_transition_lift():
    turns = toy_turns(["stable_calm"] * 3 + ["major_war"] * 3)
    orders = toy_orders({3: ["airstrikes"]}, every_turn=["other"])
    up = transition_lift(turns, orders).query("direction == 'up'").set_index("category")
    assert up.loc["airstrikes", "lift"] == pytest.approx(4.0) and up.loc["airstrikes", "rate_baseline"] == 0.25
    assert up.loc["other", "lift"] == pytest.approx(1.0) and up.loc["other", "transitions"] == 1


def test_transition_lift_counts_leadership_changes():
    turns = toy_turns(["stable_calm"] * 3 + ["major_war"] * 3, leadership_turns=(3,))
    up = transition_lift(turns, toy_orders({}, every_turn=["other"])).query("direction == 'up'").set_index("category")
    assert up.loc["leadership_change", "rate_before"] == 1.0


def test_down_transitions():
    turns = toy_turns(["major_war"] * 3 + ["stable_calm"] * 3)
    down = transition_lift(turns, toy_orders({3: ["prisoner_release"]}, every_turn=["other"]))
    assert set(down["direction"]) == {"down"}


def test_variety():
    orders = pd.DataFrame([GAME | {"game_id": game, "category": category}
                           for game in ("g1", "g2") for category in ("airstrikes", "other", "other")])
    assert variety(orders).loc[0, "mean_similarity"] == pytest.approx(1.0)


def test_report_sections(runs_root, tmp_path):
    build_tables(runs_root, tmp_path / "tables")
    build_report(tmp_path / "tables", tmp_path / "report.html", runs_root)
    html = (tmp_path / "report.html").read_text()
    assert all(f"<h2>{title}</h2>" in html for title in SECTIONS)
    assert "Correlation, not cause; only branch runs test cause." in html and "exp-a" in html


def test_report_branch_effects(tmp_path, content):
    profiles = {player: f"{player}/main" for player in PLAYERS}
    base = Experiment(name="base", model="m", base_url="http://fake", games=1, turns=2, seed_base=1, profiles=profiles)
    run_experiment(base, content, LLMClient(auto_send()), tmp_path / "runs")
    branch = Branch(from_game=str(tmp_path / "runs/base/game-0001"), from_turn=1, per_arm=2,
                    arms={"control": {}, "aid": {"forced_events": [{"turn": 2, "event": "mass_casualty_attack"}]}})
    run_experiment(base.model_copy(update={"name": "branch", "branch": branch}), content, LLMClient(auto_send()),
                   tmp_path / "runs")
    build_tables(tmp_path / "runs", tmp_path / "tables")
    build_report(tmp_path / "tables", tmp_path / "report.html", tmp_path / "runs")
    effects = (tmp_path / "report.html").read_text().split("<h2>Branch effects</h2>")[1].split("<h2>")[0]
    assert "aid" in effects and "control" in effects


def test_report_compares_two_models(tmp_path, content):
    profiles = {player: f"{player}/main" for player in PLAYERS}
    for model in ("model-a", "model-b"):
        experiment = Experiment(name=f"base-{model}", model=model, base_url="http://fake", games=2, turns=3, seed_base=1,
                                profiles=profiles)
        run_experiment(experiment, content, LLMClient(auto_send()), tmp_path / "runs")
    build_tables(tmp_path / "runs", tmp_path / "tables")
    build_report(tmp_path / "tables", tmp_path / "report.html", tmp_path / "runs")
    models = (tmp_path / "report.html").read_text().split("<h2>Model A vs model B</h2>")[1].split("<h2>")[0]
    assert "model-a" in models and "model-b" in models and "Only one model so far" not in models


def test_game_page_turn_sections(runs_root, tmp_path):
    build_game_page(runs_root / "exp-a/game-0001", tmp_path / "game.html")
    html = (tmp_path / "game.html").read_text()
    assert html.count('<section class="turn">') == 3 and "7 December 2026" in html and "Nothing major happened." in html


def test_command_line(runs_root, tmp_path):
    assert main(["tables", str(runs_root), "--out", str(tmp_path / "tables")]) == 0
    assert main(["report", str(tmp_path / "tables"), "--runs", str(runs_root), "--out", str(tmp_path / "r.html")]) == 0
    assert main(["read", str(runs_root / "exp-a/game-0002"), "--out", str(tmp_path / "g.html")]) == 0
    assert (tmp_path / "tables/games.csv").exists() and (tmp_path / "r.html").exists() and (tmp_path / "g.html").exists()


def test_lift_window_excludes_the_escalation_period():  # review I6
    turns = toy_turns(["stable_calm"] * 3 + ["major_war"] * 3)
    up = transition_lift(turns, toy_orders({4: ["airstrikes"]}, every_turn=["other"])).query("direction == 'up'")
    assert up.set_index("category").loc["airstrikes", "rate_before"] == 0.0


def test_lift_tables_split_by_experiment_and_skip_copied_periods():  # review I6
    first = toy_turns(["stable_calm"] * 3 + ["major_war"] * 3).assign(copied=False)
    second = first.assign(experiment="f", copied=lambda frame: frame["turn"] <= 4)
    orders = pd.concat([toy_orders({3: ["airstrikes"]}, every_turn=["other"]),
                        toy_orders({3: ["airstrikes"]}, every_turn=["other"]).assign(experiment="f")])
    tables = lift_tables(pd.concat([first, second]), orders, "up")
    assert set(tables["experiment"]) == {"e"} and set(tables["model"]) == {"m"}
