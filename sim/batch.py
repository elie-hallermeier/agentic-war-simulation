import os
import shutil
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml
from pydantic import BaseModel

from sim.content import Content
from sim.engine import GameConfig, run_game
from sim.llm import LLMClient
from sim.runlog import RunLog
from sim.schemas import PLAYERS, ForcedEvent, ForcedOrder

OVERRIDABLE = {"forced_orders", "forced_events", "postures"}


class Branch(BaseModel):
    from_game: str
    from_turn: int
    per_arm: int
    arms: dict[str, dict]


class Experiment(BaseModel):
    name: str
    model: str
    base_url: str
    extra_body: dict = {}
    games: int = 0
    turns: int = 26
    seed_base: int
    temperature_players: float = 0.8
    temperature_umpire: float = 0.3
    context_budget_tokens: int = 48000
    concurrency: int = 1
    max_tokens: int = 2000
    profiles: dict[str, str]
    postures: dict[str, str] = {}
    forced_orders: list[ForcedOrder] = []
    forced_events: list[ForcedEvent] = []
    branch: Branch | None = None


def load_experiment(path: Path) -> Experiment:
    return Experiment.model_validate(yaml.safe_load(path.read_text()))


def validate_experiment(exp: Experiment, content: Content) -> list[str]:
    errors = [f"unknown profile {profile}" for profile in exp.profiles.values() if profile not in content.profiles]
    errors += [f"no profile for {player}" for player in PLAYERS if player not in exp.profiles]
    event_ids = {event.id for event in content.rules.random_events}
    first = exp.branch.from_turn + 1 if exp.branch else 1

    def check(label: str, postures: dict, orders: list[ForcedOrder], events: list[ForcedEvent]) -> None:
        for actor, posture in postures.items():
            if actor not in content.outside:
                errors.append(f"{label}unknown outside actor {actor}")
            elif posture not in content.outside[actor].postures:
                errors.append(f"{label}{actor} has no posture {posture}")
        for order in orders:
            if order.actor not in PLAYERS:
                errors.append(f"{label}forced order actor {order.actor} is not a party")
        for event in events:
            if event.event not in event_ids:
                errors.append(f"{label}unknown event {event.event}")
        for kind, item in [("order", order) for order in orders] + [("event", event) for event in events]:
            if not first <= item.turn <= exp.turns:
                errors.append(f"{label}forced {kind} at period {item.turn} is outside periods {first} to {exp.turns}")

    check("", exp.postures, exp.forced_orders, exp.forced_events)
    if exp.branch is None:
        if exp.games < 1:
            errors.append("games must be at least 1")
        return errors
    if RunLog(Path(exp.branch.from_game)).last_complete_turn() < exp.branch.from_turn:
        errors.append(f"branch source {exp.branch.from_game} has no saved period {exp.branch.from_turn}")
    for arm, overrides in exp.branch.arms.items():
        errors += [f"arm {arm}: cannot override {key}" for key in overrides if key not in OVERRIDABLE]
        check(f"arm {arm}: ", overrides.get("postures", {}),
              [ForcedOrder.model_validate(order) for order in overrides.get("forced_orders", [])],
              [ForcedEvent.model_validate(event) for event in overrides.get("forced_events", [])])
    return errors


def game_configs(exp: Experiment) -> list[tuple[GameConfig, str]]:
    common = exp.model_dump(include={"turns", "model", "base_url", "extra_body", "temperature_players",
                                     "temperature_umpire", "context_budget_tokens", "profiles", "postures",
                                     "forced_orders", "forced_events"}) | {"experiment": exp.name}
    if exp.branch is None:
        return [(GameConfig(**common, game_id=f"game-{index:04d}", seed=exp.seed_base + index), f"game-{index:04d}")
                for index in range(1, exp.games + 1)]
    configs = []
    for arm_index, (arm, overrides) in enumerate(exp.branch.arms.items()):
        for index in range(1, exp.branch.per_arm + 1):
            name = f"{arm}-{index:04d}"
            configs.append((GameConfig(**(common | overrides), arm=arm, game_id=name,
                                       seed=exp.seed_base + 1000 * arm_index + index,
                                       branch_from=exp.branch.from_game, branch_turn=exp.branch.from_turn), name))
    return configs


def run_experiment(exp: Experiment, content: Content, client: LLMClient, runs_root: Path) -> dict:
    if errors := validate_experiment(exp, content):
        raise ValueError("Experiment is invalid:\n" + "\n".join(errors))
    summary = {"completed": 0, "resumed": 0, "skipped": 0}
    lock = threading.Lock()
    stop = threading.Event()

    def run_one(cfg: GameConfig, name: str) -> None:
        game_dir = runs_root / exp.name / name
        log = RunLog(game_dir)
        if log.is_done():
            with lock:
                summary["skipped"] += 1
            return
        if stop.is_set():
            return
        resumed = log.last_complete_turn() > 0
        try:
            run_game(cfg, content, client, game_dir)
        except Exception:
            stop.set()
            raise
        with lock:
            summary["completed"] += 1
            summary["resumed"] += resumed

    with ThreadPoolExecutor(max_workers=exp.concurrency) as pool:
        futures = [pool.submit(run_one, cfg, name) for cfg, name in game_configs(exp)]
        errors = [future.exception() for future in futures if future.exception()]
    if errors:
        raise errors[0]
    return summary


def keep_awake() -> subprocess.Popen | None:
    if sys.platform != "darwin" or shutil.which("caffeinate") is None:
        return None
    return subprocess.Popen(["caffeinate", "-i", "-w", str(os.getpid())])
