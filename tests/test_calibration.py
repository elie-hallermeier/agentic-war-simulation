from pathlib import Path

import pytest
import yaml

from sim.content import load_content

CONFIG = Path(__file__).parents[1] / "config"
BANDS = yaml.safe_load((CONFIG / "parts" / "calibration_bands.yaml").read_text())
RULES = load_content(CONFIG).rules


def expected_killed(category: str, scale: str) -> float:
    effects = RULES.categories[category].on_success
    per_unit = sum((low + high) / 2 for key, (low, high) in effects.items() if key.startswith("target_casualties."))
    return per_unit * RULES.scales[scale]


@pytest.mark.parametrize("category, scale", [(category, scale) for category, scales in BANDS.items() for scale in scales])
def test_expected_fatalities_within_band(category, scale):
    band = BANDS[category][scale]
    assert band["low"] <= expected_killed(category, scale) <= band["high"], band["source"]


def test_bands_cover_the_main_violent_categories():
    for category in ("airstrikes", "ground_operation", "rocket_fire"):
        assert set(BANDS[category]) == {"small", "medium", "large"}
