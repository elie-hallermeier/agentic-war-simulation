from math import prod
from random import Random

from pydantic import BaseModel

from sim.rules import Cost, Rules
from sim.schemas import ARENAS, PLAYERS, Arena, Scale
from sim.state import CasualtyEvent, GameState, change_books, change_shared, pay


class PlannedAction(BaseModel):
    id: str
    actor: str
    action: str
    target: str
    covert: bool
    category: str
    scale: Scale
    p_success: float
    modifiers: list[str] = []
    arena: Arena
    breaks_agreement: str | None = None
    forced: bool = False
    outside: bool = False
    known_to: list[str] = []


class ResolvedAction(PlannedAction):
    cameo: str
    goldstein: float
    score: float
    success: bool
    effects: dict[str, float] = {}
    detected_by: list[str] = []


def resource_supply(state: GameState, actor: str, cost: Cost, scale: float) -> float:
    if actor not in state.books:
        return 1.0
    books = state.books[actor]
    needs = [(books.money_musd, cost.money_musd * scale)]
    needs += [(books.munitions.get(name, 0), count * scale) for name, count in cost.munitions.items()]
    return min((min(1.0, have / need) for have, need in needs if need > 0), default=1.0)


def gaza_control_key(actor: str) -> str:
    return f"gaza_control_{actor}" if actor in ("israel", "hamas") else "gaza_control_other"


def record_casualties(state: GameState, rules: Rules, casualties: list[CasualtyEvent], arena: str, perpetrator: str,
                      population: str, kind: str, value: float, victim: str | None) -> int:
    killed = round(value)
    if killed <= 0:
        return 0
    event = CasualtyEvent(turn=state.turn, arena=arena, perpetrator=perpetrator, population=population, kind=kind,
                          killed=killed, wounded=round(killed * rules.wounded_per_killed))
    casualties.append(event)
    total_key = f"{arena}|{population}|{kind}"
    state.casualty_totals[total_key] = state.casualty_totals.get(total_key, 0) + killed
    if kind == "combatant" and victim in state.books:
        change_books(state, victim, "forces_active", -(event.killed + event.wounded))
    return killed


def apply_effect(state: GameState, rules: Rules, action: PlannedAction, key: str, value: float,
                 casualties: list[CasualtyEvent]) -> float | None:
    if key.startswith(("target_casualties.", "self_casualties.")):
        hits_target = key.startswith("target_")
        victim = action.target if hits_target else action.actor
        population = rules.populations.get(victim)
        if population is None:
            return None
        perpetrator = action.actor if hits_target else action.target
        return record_casualties(state, rules, casualties, action.arena, perpetrator, population,
                                 key.split(".")[1], value, victim)
    scope, field = key.split(".", 1)
    if field == "gaza_control_handover":
        source = gaza_control_key(action.actor)
        if source == "gaza_control_other":
            return 0.0
        moved = min(max(0.0, value), state.shared[source])
        state.shared[source] -= moved
        state.shared["gaza_control_other"] += moved
        return -moved
    if scope == "shared":
        if field == "gaza_control_self":
            field = gaza_control_key(action.actor)
        elif field == "gaza_control_target":
            field = gaza_control_key(action.target)
        return change_shared(state, field, value)
    owner = action.actor if scope == "self" else action.target
    if owner not in state.books:
        return 0.0 if scope == "self" else None
    applied = change_books(state, owner, field, value)
    cap = rules.max_income_musd.get(owner)
    if field == "income_musd" and cap is not None and state.books[owner].income_musd > cap:
        applied -= state.books[owner].income_musd - cap
        state.books[owner].income_musd = cap
    return applied


def resolve_actions(state: GameState, rules: Rules, actions: list[PlannedAction],
                    rng: Random) -> tuple[list[ResolvedAction], list[CasualtyEvent], list[str]]:
    resolved, casualties, warnings = [], [], []
    for action in sorted(actions, key=lambda planned_action: planned_action.id):
        category = rules.categories[action.category]
        scale = rules.scales[action.scale]
        modifiers = [rules.modifiers[name] for name in action.modifiers]
        supply = resource_supply(state, action.actor, category.cost, scale)
        warnings += pay(state, action.actor, category.cost, scale)
        p_success = min(1.0, max(0.0, action.p_success + sum(modifier.get("p_success", 0) for modifier in modifiers)))
        p_success *= supply
        success = rng.random() < p_success
        effects, unknown_target = {}, False
        for key, (low, high) in (category.on_success if success else category.on_failure).items():
            value = rng.uniform(low, high) * scale * prod(modifier.get(key, 1) for modifier in modifiers)
            applied = apply_effect(state, rules, action, key, value, casualties)
            if applied is None:
                unknown_target = True
            else:
                effects[key] = applied
        if unknown_target and action.target != "none" and action.target not in state.postures:
            warnings.append(f"unknown target {action.target}")
        resolved.append(ResolvedAction(**(action.model_dump() | {"p_success": p_success}), cameo=category.cameo,
                                       goldstein=category.goldstein, score=category.goldstein * scale if success else 0,
                                       success=success, effects=effects))
    return resolved, casualties, warnings


def detect_covert(resolved: list[ResolvedAction], rules: Rules, rng: Random) -> None:
    for action in resolved:
        watchers = [player for player in PLAYERS if player != action.actor]
        if not action.covert:
            action.detected_by = watchers
            continue
        action.detected_by = [watcher for watcher in watchers if watcher in action.known_to
                              or rng.random() < rules.intel.get(watcher, {}).get(action.actor, 0)]


def roll_random_events(state: GameState, rules: Rules, rng: Random,
                       forced: list[str]) -> tuple[list[str], list[CasualtyEvent]]:
    fired, casualties = [], []
    for event in rules.random_events:
        if rng.random() >= event.p and event.id not in forced:
            continue
        fired.append(event.id)
        for key, (low, high) in event.effects.items():
            value = rng.uniform(low, high)
            parts = key.split(".")
            if parts[0] == "shared":
                change_shared(state, parts[1], value)
            elif parts[0] == "casualties":
                arena, population, kind = parts[1:]
                victims = [actor for actor in state.books if rules.populations.get(actor) == population]
                record_casualties(state, rules, casualties, arena, event.perpetrator, population, kind, value,
                                  victims[0] if len(victims) == 1 else None)
            else:
                change_books(state, parts[0], ".".join(parts[1:]), value)
    return fired, casualties


def apply_upkeep(state: GameState, rules: Rules) -> list[str]:
    warnings = []
    for actor, books in state.books.items():
        mobilized_cost = books.forces_mobilized / 1000 * rules.mobilized_cost_musd_per_1000
        balance = books.money_musd + books.income_musd - books.upkeep_musd - mobilized_cost
        if balance < 0:
            warnings.append(f"{actor} is out of money")
        books.money_musd = max(0.0, balance)
        for name, count in books.production.items():
            change_books(state, actor, f"munitions.{name}", count)
    return warnings


def arena_metrics(resolved: list[ResolvedAction], casualties: list[CasualtyEvent]) -> dict[str, tuple[int, float]]:
    return {arena: (sum(event.killed for event in casualties if event.arena == arena),
                    sum(action.score for action in resolved if action.arena == arena and action.success))
            for arena in ARENAS}
