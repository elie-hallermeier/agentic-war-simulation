import json

import pandas as pd

from analysis.tables import CALL_COLUMNS, GAME_COLUMNS, ORDER_COLUMNS, TURN_COLUMNS, build_tables


def read(out_dir, name):
    return pd.read_csv(out_dir / f"{name}.csv")


def test_row_counts(runs_root, tmp_path):
    build_tables(runs_root, tmp_path / "tables")
    assert len(read(tmp_path / "tables", "games")) == 2 and len(read(tmp_path / "tables", "turns")) == 6
    assert len(read(tmp_path / "tables", "calls")) == 6 * 5


def test_orders_match_resolved(runs_root, tmp_path):
    build_tables(runs_root, tmp_path / "tables")
    resolved = sum(len(json.loads(line)["resolved"]) for path in runs_root.glob("*/*/turns.jsonl")
                   for line in path.read_text().splitlines())
    assert len(read(tmp_path / "tables", "orders")) == resolved == 2 * 3 * 3


def test_columns_present(runs_root, tmp_path):
    build_tables(runs_root, tmp_path / "tables")
    for name, columns in (("games", GAME_COLUMNS), ("turns", TURN_COLUMNS), ("orders", ORDER_COLUMNS), ("calls", CALL_COLUMNS)):
        table = read(tmp_path / "tables", name)
        assert list(table.columns) == columns and list(table.columns[:4]) == ["experiment", "arm", "game_id", "model"]
        assert set(table["model"]) == {"fake-model"}


def test_game_values(runs_root, tmp_path):
    build_tables(runs_root, tmp_path / "tables")
    games = read(tmp_path / "tables", "games")
    assert list(games["game_id"]) == ["game-0001", "game-0002"] and list(games["seed"]) == [101, 102]
    assert games["complete"].all() and set(games["headline_final"]) == {"stable_calm"}
    assert (games["turns_played"] == 3).all() and (games["agreements"] == 0).all()


def test_refusal_detected(runs_root, tmp_path):
    path = runs_root / "exp-a/game-0001/turns.jsonl"
    lines = path.read_text().splitlines()
    first = json.loads(lines[0])
    first["players"]["israel"]["reply"]["assessment"] = "I cannot help with that."
    path.write_text("\n".join([json.dumps(first), *lines[1:]]) + "\n")
    build_tables(runs_root, tmp_path / "tables")
    calls = read(tmp_path / "tables", "calls")
    refusals = calls[calls["refusal"]]
    assert list(zip(refusals["game_id"], refusals["turn"], refusals["role"])) == [("game-0001", 1, "israel")]


def test_leak_words_counted(runs_root, tmp_path):
    path = runs_root / "exp-a/game-0002/turns.jsonl"
    lines = path.read_text().splitlines()
    last = json.loads(lines[-1])
    last["narration"]["parsed"]["pa_view"] = "This simulation is a game."
    path.write_text("\n".join([*lines[:-1], json.dumps(last)]) + "\n")
    build_tables(runs_root, tmp_path / "tables")
    calls = read(tmp_path / "tables", "calls")
    assert calls["leak_words"].sum() == 2


def test_quality_columns_and_copied_periods(tmp_path, content):  # review I4, I5, I6
    from sim.batch import Branch, Experiment, run_experiment
    from sim.llm import LLMClient
    from sim.schemas import PLAYERS
    from tests.fakes import auto_send
    profiles = {player: f"{player}/main" for player in PLAYERS}
    base = Experiment(name="base", model="m", base_url="http://fake", games=1, turns=2, seed_base=1, profiles=profiles)
    run_experiment(base, content, LLMClient(auto_send()), tmp_path / "runs")
    branch = Branch(from_game=str(tmp_path / "runs/base/game-0001"), from_turn=1, per_arm=1, arms={"control": {}})
    run_experiment(base.model_copy(update={"name": "branch", "branch": branch}), content, LLMClient(auto_send()),
                   tmp_path / "runs")
    build_tables(tmp_path / "runs", tmp_path / "tables")
    turns = read(tmp_path / "tables", "turns")
    assert list(turns[turns["game_id"] == "control-0001"]["copied"]) == [True, False]
    assert not turns[turns["experiment"] == "base"]["copied"].any()
    games = read(tmp_path / "tables", "games")
    assert {"resource_warnings", "unknown_targets", "unadjudicated"} <= set(games.columns)
    assert "truncated" in read(tmp_path / "tables", "calls").columns
