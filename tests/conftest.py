from pathlib import Path

import pytest

from sim.content import load_content
from sim.schemas import PLAYERS
from sim.state import initial_state

FIXTURE_CONFIG = Path(__file__).parent / "fixtures" / "config"


@pytest.fixture
def content():
    return load_content(FIXTURE_CONFIG)


@pytest.fixture
def state(content):
    return initial_state(content, {player: f"{player}/main" for player in PLAYERS}, {})


@pytest.fixture
def runs_root(tmp_path, content):
    from sim.batch import Experiment, run_experiment
    from sim.llm import LLMClient
    from tests.fakes import auto_send
    experiment = Experiment(name="exp-a", model="fake-model", base_url="http://fake", games=2, turns=3, seed_base=100,
                            profiles={player: f"{player}/main" for player in PLAYERS})
    run_experiment(experiment, content, LLMClient(auto_send()), tmp_path / "runs")
    return tmp_path / "runs"
