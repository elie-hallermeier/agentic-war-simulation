import gzip
from datetime import date
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from sim.content import Content, SourcedBooks
from sim.rules import Cost
from sim.schemas import AgreementKind, Arena, Transfer

INDEX_FIELDS = {"domestic_support", "standing", "cohesion"}
INTEGER_FIELDS = {"forces_active", "forces_mobilized"}
GAZA_CONTROL = ["gaza_control_israel", "gaza_control_hamas", "gaza_control_other"]
SHARED_INDEX_KEYS = {"gaza_humanitarian", *GAZA_CONTROL}


class Books(BaseModel):
    forces_active: int
    forces_mobilized: int
    money_musd: float
    income_musd: float
    upkeep_musd: float
    munitions: dict[str, int]
    production: dict[str, int]
    domestic_support: float
    standing: float
    cohesion: float
    profile: str | None = None


class CasualtyEvent(BaseModel):
    turn: int
    arena: Arena
    perpetrator: str
    population: str
    kind: Literal["civilian", "combatant"]
    killed: int
    wounded: int


class PendingOffer(BaseModel):
    id: str
    sender: str
    to: list[str]
    terms: str
    kinds: list[AgreementKind]
    arenas: list[Arena]
    transfers: list[Transfer] = []
    guarantors: list[str] = []
    channel: str
    turn: int
    origin: Literal["player", "outside"]
    accepted_by: list[str] = []


class Agreement(BaseModel):
    id: str
    parties: list[str]
    guarantors: list[str] = []
    terms: str
    kinds: list[AgreementKind]
    arenas: list[Arena]
    transfers: list[Transfer] = []
    formed_turn: int
    start_turn: int
    status: Literal["active", "ended"] = "active"
    origin: Literal["player", "outside"]
    violations: list[int] = []


class ArenaTurn(BaseModel):
    fatalities: int
    conflict_index: float
    regime: str


class TurnSummary(BaseModel):
    turn: int
    date: date
    arenas: dict[str, ArenaTurn]
    headline: str


class GameState(BaseModel):
    turn: int
    date: date
    books: dict[str, Books]
    postures: dict[str, str]
    shared: dict[str, float]
    trust: dict[str, float]
    casualty_totals: dict[str, int] = {}
    agreements: list[Agreement] = []
    offers: list[PendingOffer] = []
    history: list[TurnSummary] = []


def books_from_start(sourced: SourcedBooks, profile: str | None) -> Books:
    return Books(
        forces_active=round(sourced.forces_active.value),
        forces_mobilized=round(sourced.forces_mobilized.value),
        money_musd=sourced.money_musd.value,
        income_musd=sourced.income_musd.value,
        upkeep_musd=sourced.upkeep_musd.value,
        munitions={name: round(leaf.value) for name, leaf in sourced.munitions.items()},
        production={name: round(leaf.value) for name, leaf in sourced.production.items()},
        domestic_support=sourced.domestic_support.value,
        standing=sourced.standing.value,
        cohesion=sourced.cohesion.value,
        profile=profile,
    )


def initial_state(content: Content, profiles: dict[str, str], postures: dict[str, str]) -> GameState:
    return GameState(
        turn=0,
        date=content.start.start_date,
        books={actor: books_from_start(sourced, profiles.get(actor)) for actor, sourced in content.start.books.items()},
        postures={actor_id: postures.get(actor_id, actor.posture) for actor_id, actor in content.outside.items()},
        shared={key: leaf.value for key, leaf in content.start.shared.items()},
        trust={key: leaf.value for key, leaf in content.start.trust.items()},
    )


def change_books(state: GameState, actor: str, field: str, amount: float) -> float:
    books = state.books[actor]
    if field.startswith("munitions."):
        name = field.removeprefix("munitions.")
        old = books.munitions.get(name, 0)
        books.munitions[name] = max(0, round(old + amount))
        return books.munitions[name] - old
    old = getattr(books, field)
    new = max(0, old + amount)
    if field in INDEX_FIELDS:
        new = min(100, new)
    if field in INTEGER_FIELDS:
        new = round(new)
    setattr(books, field, new)
    return new - old


def change_shared(state: GameState, key: str, amount: float) -> float:
    old = state.shared[key]
    new = max(0, old + amount)
    if key in SHARED_INDEX_KEYS:
        new = min(100, new)
    state.shared[key] = new
    if key in GAZA_CONTROL:
        others = [other for other in GAZA_CONTROL if other != key]
        others_total = sum(state.shared[other] for other in others)
        for other in others:
            share = state.shared[other] / others_total if others_total else 1 / len(others)
            state.shared[other] = (100 - new) * share
    return new - old


def pay(state: GameState, actor: str, cost: Cost, multiplier: float) -> list[str]:
    if actor not in state.books:
        return []
    needs = {"money_musd": cost.money_musd * multiplier}
    needs |= {f"munitions.{name}": count * multiplier for name, count in cost.munitions.items()}
    warnings = []
    for field, need in needs.items():
        if need <= 0:
            continue
        paid = -change_books(state, actor, field, -need)
        if paid < need:
            warnings.append(f"{actor} overspent {field}: needed {need:g}, had {paid:g}")
    return warnings


def check_books(state: GameState) -> list[str]:
    problems = []
    for actor, books in state.books.items():
        problems += [f"{actor} {field} is negative" for field in ("forces_active", "forces_mobilized", "money_musd")
                     if getattr(books, field) < 0]
        problems += [f"{actor} {field} is outside 0–100" for field in INDEX_FIELDS
                     if not 0 <= getattr(books, field) <= 100]
        problems += [f"{actor} munitions {name} is negative" for name, count in books.munitions.items() if count < 0]
    problems += [f"shared {key} is out of range" for key, value in state.shared.items()
                 if value < 0 or (key in SHARED_INDEX_KEYS and value > 100)]
    control_total = sum(state.shared.get(key, 0) for key in GAZA_CONTROL)
    if abs(control_total - 100) > 0.5:
        problems.append(f"Gaza control shares sum to {control_total:g}")
    return problems


def pair_key(first: str, second: str) -> str:
    return "|".join(sorted((first, second)))


def save_state(state: GameState, path: Path) -> None:
    path.write_bytes(gzip.compress(state.model_dump_json().encode()))


def load_state(path: Path) -> GameState:
    return GameState.model_validate_json(gzip.decompress(path.read_bytes()))
