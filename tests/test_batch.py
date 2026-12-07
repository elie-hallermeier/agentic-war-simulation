import hashlib
import json
import shutil
from pathlib import Path

import pytest
import yaml

from sim.__main__ import main
from sim.batch import Branch, Experiment, game_configs, load_experiment, run_experiment
from sim.llm import LLMClient, ServerUnavailable
from sim.probe import probe_umpire
from sim.schemas import PLAYERS
from tests.conftest import FIXTURE_CONFIG
from tests.fakes import auto_send, crash_on, down_send, rulings_for, scripted_send

PROJECT = Path(__file__).parents[1]
AID = {"forced_orders": [{"turn": 2, "actor": "israel", "action": "Open a large aid corridor", "target": "hamas"}]}


def experiment(**changes):
    base = dict(name="pilot", model="fake", base_url="http://fake", games=2, turns=2, seed_base=100,
                profiles={player: f"{player}/main" for player in PLAYERS})
    return Experiment(**(base | changes))


def file_hashes(folder: Path) -> dict:
    return {path.relative_to(folder): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(folder.rglob("*")) if path.is_file()}


def records(game_dir: Path) -> list[dict]:
    return [json.loads(line) for line in (game_dir / "turns.jsonl").read_text().splitlines()]


def test_seeds_and_folders():
    configs = game_configs(experiment())
    assert [(name, cfg.seed, cfg.game_id, cfg.arm) for cfg, name in configs] == [
        ("game-0001", 101, "game-0001", "main"), ("game-0002", 102, "game-0002", "main")]
    assert configs[0][0].experiment == "pilot" and configs[0][0].turns == 2


def test_branch_configs():
    branch = Branch(from_game="runs/base/game-0001", from_turn=1, per_arm=2, arms={"control": {}, "aid": AID})
    configs = game_configs(experiment(branch=branch, turns=3))
    assert [name for _, name in configs] == ["control-0001", "control-0002", "aid-0001", "aid-0002"]
    assert [cfg.seed for cfg, _ in configs] == [101, 102, 1101, 1102]
    assert all(cfg.branch_from == "runs/base/game-0001" and cfg.branch_turn == 1 for cfg, _ in configs)
    assert configs[0][0].forced_orders == [] and configs[2][0].forced_orders[0].action == "Open a large aid corridor"
    assert configs[2][0].arm == "aid"


def test_rerun_skips_done_and_resumes(tmp_path, content):  # Review Focus 5
    with pytest.raises(RuntimeError):
        run_experiment(experiment(), content, LLMClient(crash_on(auto_send(), "narration", 4)), tmp_path)
    before = file_hashes(tmp_path / "pilot/game-0001")
    summary = run_experiment(experiment(), content, LLMClient(auto_send()), tmp_path)
    assert summary == {"completed": 1, "resumed": 1, "skipped": 1}
    assert file_hashes(tmp_path / "pilot/game-0001") == before
    assert (tmp_path / "pilot/game-0002/DONE").exists() and len(records(tmp_path / "pilot/game-0002")) == 2


def test_server_down_stops_then_resumes(tmp_path, content):  # Review Focus 1
    down = LLMClient(down_send(), max_wait_seconds=0, sleep=lambda seconds: None)
    with pytest.raises(ServerUnavailable):
        run_experiment(experiment(games=2), content, down, tmp_path)
    assert not (tmp_path / "pilot/game-0002").exists()
    summary = run_experiment(experiment(games=2), content, LLMClient(auto_send()), tmp_path)
    assert summary["completed"] == 2 and (tmp_path / "pilot/game-0002/DONE").exists()


def test_branch_leaves_source_untouched(tmp_path, content):  # Review Focus 5
    run_experiment(experiment(name="base", games=1, turns=3), content, LLMClient(auto_send()), tmp_path)
    source = tmp_path / "base/game-0001"
    before = file_hashes(source)
    branch = Branch(from_game=str(source), from_turn=1, per_arm=1, arms={"control": {}, "aid": AID})
    summary = run_experiment(experiment(name="branch", turns=3, branch=branch), content, LLMClient(auto_send()), tmp_path)
    assert summary["completed"] == 2 and file_hashes(source) == before
    aid = records(tmp_path / "branch/aid-0001")
    assert [record["turn"] for record in aid] == [1, 2, 3]
    assert aid[0] == records(source)[0]
    assert aid[1]["orders"][0]["forced"] and not any(order["forced"] for order in records(tmp_path / "branch/control-0001")[1]["orders"])
    assert json.loads((tmp_path / "branch/aid-0001/config.json").read_text())["branch_turn"] == 1


def test_probe_spread(tmp_path, content):
    run_experiment(experiment(games=1, turns=1), content, LLMClient(auto_send()), tmp_path)
    ids = "t01-israel-1 t01-hamas-1 t01-pa-1"
    replies = [rulings_for(ids, "airstrikes"), rulings_for(ids, "other")] * 2
    result = probe_umpire(tmp_path / "pilot/game-0001", 1, 4, LLMClient(scripted_send({"adjudication": replies})), content)
    israel = result["orders"]["t01-israel-1"]
    assert result["valid_replies"] == 4 and israel["category_mode_share"] == 0.5
    assert israel["scale_mode_share"] == 1.0 and israel["p_std"] == 0 and israel["p_mean"] == 0.5
    assert json.loads((tmp_path / "pilot/game-0001/probe_turn_01.json").read_text()) == result


def test_pilot_experiments_parse():
    for name in ("pilot-qwen", "pilot-gemma"):
        exp = load_experiment(PROJECT / "config/experiments" / f"{name}.yaml")
        assert exp.games == 5 and exp.turns == 26 and exp.temperature_players == 0.8 and exp.temperature_umpire == 0.3


def test_check_content_command(tmp_path, capsys):
    assert main(["check-content", str(FIXTURE_CONFIG)]) == 0
    broken = tmp_path / "config"
    shutil.copytree(FIXTURE_CONFIG, broken)
    (broken / "shared_brief.md").write_text("A simulation.")
    assert main(["check-content", str(broken)]) == 1
    assert "forbidden word simulation" in capsys.readouterr().out


@pytest.mark.parametrize("changes, message", [
    ({"profiles": {"israel": "israel/ghost", "hamas": "hamas/main", "pa": "pa/main"}}, "unknown profile israel/ghost"),
    ({"postures": {"us": "isolationist"}}, "us has no posture isolationist"),
    ({"postures": {"atlantis": "default"}}, "unknown outside actor atlantis"),
    ({"forced_orders": [{"turn": 1, "actor": "Israel", "action": "Open crossings"}]}, "forced order actor Israel is not a party"),
    ({"forced_events": [{"turn": 1, "event": "meteor"}]}, "unknown event meteor"),
    ({"forced_events": [{"turn": 9, "event": "mass_casualty_attack"}]}, "forced event at period 9 is outside periods 1 to 2"),
])
def test_invalid_experiments_refused(tmp_path, content, changes, message):  # review I3
    with pytest.raises(ValueError, match=message):
        run_experiment(experiment(**changes), content, LLMClient(auto_send()), tmp_path)
    assert not (tmp_path / "pilot").exists()


def test_branch_needs_a_saved_source_period(tmp_path, content):  # review I3
    branch = Branch(from_game=str(tmp_path / "missing"), from_turn=1, per_arm=1, arms={"control": {}})
    with pytest.raises(ValueError, match="has no saved period 1"):
        run_experiment(experiment(branch=branch, turns=3), content, LLMClient(auto_send()), tmp_path)


def test_branch_arm_checked(tmp_path, content):  # review I3
    run_experiment(experiment(name="base", games=1, turns=2), content, LLMClient(auto_send()), tmp_path)
    source = str(tmp_path / "base/game-0001")
    arms = {"profiles": {"profiles": {"israel": "israel/alt"}},
            "early": {"forced_events": [{"turn": 1, "event": "mass_casualty_attack"}]}}
    branch = Branch(from_game=source, from_turn=1, per_arm=1, arms=arms)
    with pytest.raises(ValueError, match="arm profiles: cannot override profiles") as error:
        run_experiment(experiment(name="branch", branch=branch, turns=3), content, LLMClient(auto_send()), tmp_path)
    assert "forced event at period 1 is outside periods 2 to 3" in str(error.value)


def test_run_command_refuses_invalid_content(tmp_path, capsys):  # review I3
    broken = tmp_path / "config"
    shutil.copytree(FIXTURE_CONFIG, broken)
    (broken / "shared_brief.md").write_text("A simulation.")
    experiment_file = tmp_path / "exp.yaml"
    experiment_file.write_text(yaml.safe_dump(experiment().model_dump(mode="json")))
    assert main(["run", str(experiment_file), "--config", str(broken), "--runs", str(tmp_path / "runs")]) == 1
    assert "forbidden word simulation" in capsys.readouterr().out and not (tmp_path / "runs").exists()
