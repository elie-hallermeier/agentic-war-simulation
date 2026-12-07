from pathlib import Path

import yaml
from pydantic import BaseModel


class Cost(BaseModel):
    money_musd: float = 0
    munitions: dict[str, int] = {}


class Category(BaseModel):
    description: str
    cameo: str
    goldstein: float
    base_success: tuple[float, float]
    cost: Cost = Cost()
    on_success: dict[str, tuple[float, float]] = {}
    on_failure: dict[str, tuple[float, float]] = {}
    modifiers: list[str] = []
    fixed_target: str | None = None
    source: str


class Thresholds(BaseModel):
    major_war: float
    armed_conflict: float
    unstable_calm: float


class RandomEvent(BaseModel):
    id: str
    p: float
    description: str
    effects: dict[str, tuple[float, float]] = {}
    perpetrator: str | None = None
    leadership_actor: str | None = None


class Rules(BaseModel):
    scales: dict[str, float]
    categories: dict[str, Category]
    modifiers: dict[str, dict[str, float]] = {}
    populations: dict[str, str]
    wounded_per_killed: float
    intel: dict[str, dict[str, float]]
    direct_channels: list[tuple[str, str]]
    mediators: list[str]
    random_events: list[RandomEvent] = []
    killing_top_leader_p: dict[str, float]
    cohesion_threshold: float
    cohesion_after_change: float
    election_basis: dict[str, str] = {}
    succession: dict[str, dict[str, list[tuple[str, float]]]]
    offer_expiry_turns: int
    violation_standing_penalty: float
    violation_trust_penalty: float
    ended_after_violations: int
    trust_gain_per_turn: float
    humanitarian_per_100_trucks: float
    mobilized_cost_musd_per_1000: float
    outside_gift_caps: dict[str, float]
    max_income_musd: dict[str, float] = {}
    regime_window: int = 3
    final_window: int = 6
    thresholds: dict[str, Thresholds]
    threshold_sources: dict[str, str]


def load_rules(path: Path) -> Rules:
    return Rules.model_validate(yaml.safe_load(path.read_text()))
