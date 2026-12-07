import re
from datetime import date, timedelta
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel

from sim.rules import Rules, load_rules
from sim.schemas import ARENAS, PLAYERS

FORBIDDEN_WORDS = ["experiment", "simulation", "simulated", "wargame", "war game", "game", "language model", "LLM"]
BOOKS_FIELDS = ["forces_active", "forces_mobilized", "money_musd", "income_musd", "upkeep_musd",
                "domestic_support", "standing", "cohesion"]
REQUIRED_CATEGORIES = ["other", "targeted_killing", "diplomacy_offer", "diplomacy_accept", "diplomacy_reject"]
FIXED_CATEGORY_KEYS = {"target_casualties.civilian", "target_casualties.combatant", "self_casualties.combatant",
                       "shared.gaza_control_self", "shared.gaza_control_target",
                       "shared.gaza_control_handover"}
YEAR = timedelta(days=364)
PLAYER_ALIASES = {
    "israel": ["israel", "idf", "israeli government", "government of israel", "israel defense forces"],
    "hamas": ["hamas", "qassam brigades", "al-qassam brigades", "hamas leadership"],
    "pa": ["pa", "palestinian authority", "fatah", "plo", "pa leadership"],
}


class Sourced(BaseModel):
    value: float
    source: str


class SourcedBooks(BaseModel):
    forces_active: Sourced
    forces_mobilized: Sourced
    money_musd: Sourced
    income_musd: Sourced
    upkeep_musd: Sourced
    munitions: dict[str, Sourced] = {}
    production: dict[str, Sourced] = {}
    domestic_support: Sourced
    standing: Sourced
    cohesion: Sourced


class StartState(BaseModel):
    as_of: date
    start_date: date
    books: dict[str, SourcedBooks]
    shared: dict[str, Sourced]
    trust: dict[str, Sourced]


class CalendarEntry(BaseModel):
    date: date
    event: str
    type: Literal["election", "other"] = "other"
    actor: str | None = None


class OutsideActor(BaseModel):
    name: str
    profile: str
    posture: str
    postures: dict[str, str]
    can_propose: list[str] = []
    armed: bool = False


class Content(BaseModel):
    shared_brief: str
    calendar: list[CalendarEntry]
    profiles: dict[str, str]
    outside: dict[str, OutsideActor]
    start: StartState
    rules: Rules


def load_content(config_dir: Path) -> Content:
    profiles = {f"{path.parent.name}/{path.stem}": path.read_text()
                for path in sorted((config_dir / "actors").glob("*/*.md"))}
    return Content(
        shared_brief=(config_dir / "shared_brief.md").read_text(),
        calendar=yaml.safe_load((config_dir / "calendar.yaml").read_text()) or [],
        profiles=profiles,
        outside=yaml.safe_load((config_dir / "outside_actors.yaml").read_text()),
        start=yaml.safe_load((config_dir / "start_state.yaml").read_text()),
        rules=load_rules(config_dir / "rules.yaml"),
    )


def actor_aliases(content: "Content") -> dict[str, str]:
    aliases = {alias: player for player, names in PLAYER_ALIASES.items() for alias in names}
    for actor_id, actor in content.outside.items():
        aliases[actor_id.replace("_", " ")] = actor_id
        aliases[actor.name.lower()] = actor_id
    return aliases


def canonical_actor(name: str, aliases: dict[str, str]) -> str:
    cleaned = " ".join(name.strip().lower().replace("_", " ").split())
    for candidate in (cleaned, cleaned.removeprefix("the ")):
        if candidate in aliases:
            return aliases[candidate]
    return cleaned.replace(" ", "_")


def find_forbidden_words(text: str) -> list[str]:
    return [word for word in FORBIDDEN_WORDS if re.search(rf"\b{re.escape(word)}\b", text, re.IGNORECASE)]


def is_books_field(field: str) -> bool:
    return field in BOOKS_FIELDS or (field.startswith("munitions.") and field != "munitions.")


def is_category_key(key: str, start: StartState) -> bool:
    if key in FIXED_CATEGORY_KEYS:
        return True
    scope, _, field = key.partition(".")
    if scope in ("self", "target"):
        return is_books_field(field)
    return scope == "shared" and field in start.shared


def is_event_key(key: str, content: Content, perpetrator: str | None) -> bool:
    parts = key.split(".")
    if parts[0] == "shared":
        return len(parts) == 2 and parts[1] in content.start.shared
    if parts[0] == "casualties":
        return (len(parts) == 4 and parts[1] in ARENAS and parts[2] in content.rules.populations.values()
                and parts[3] in ("civilian", "combatant") and perpetrator is not None)
    return parts[0] in content.start.books and is_books_field(".".join(parts[1:]))


def sourced_leaves(start: StartState):
    for actor, books in start.books.items():
        for field, value in books:
            if isinstance(value, dict):
                for name, leaf in value.items():
                    yield f"books.{actor}.{field}.{name}", leaf
            else:
                yield f"books.{actor}.{field}", value
    for key, leaf in start.shared.items():
        yield f"shared.{key}", leaf
    for key, leaf in start.trust.items():
        yield f"trust.{key}", leaf


def prompt_texts(content: Content) -> dict[str, str]:
    texts = {"shared brief": content.shared_brief}
    texts |= {f"profile {profile_id}": text for profile_id, text in content.profiles.items()}
    for actor_id, actor in content.outside.items():
        texts[f"outside actor {actor_id}"] = actor.profile
        texts |= {f"outside actor {actor_id} posture {name}": text for name, text in actor.postures.items()}
    texts |= {f"category {name}": category.description for name, category in content.rules.categories.items()}
    return texts


def validate_content(content: Content) -> list[str]:
    rules, start = content.rules, content.start
    errors = []

    for player in PLAYERS:
        if f"{player}/main" not in content.profiles:
            errors.append(f"player {player} has no main profile")
        if player not in start.books:
            errors.append(f"player {player} has no books")
    for player, causes in rules.succession.items():
        for cause, options in causes.items():
            errors += [f"succession {player} {cause}: unknown profile {profile_id}"
                       for profile_id, _ in options if profile_id not in content.profiles]

    errors += [f"{path} has no source" for path, leaf in sourced_leaves(start) if not leaf.source.strip()]
    errors += [f"category {name} has no source" for name, category in rules.categories.items()
               if not category.source.strip()]

    armed = [actor_id for actor_id, actor in content.outside.items() if actor.armed]
    errors += [f"armed actor {actor_id} has no books" for actor_id in armed if actor_id not in start.books]
    errors += [f"{actor_id} has no population" for actor_id in PLAYERS + armed if actor_id not in rules.populations]

    for name, category in rules.categories.items():
        errors += [f"category {name}: bad effect key {key}"
                   for key in [*category.on_success, *category.on_failure] if not is_category_key(key, start)]
        errors += [f"category {name}: unknown modifier {modifier}"
                   for modifier in category.modifiers if modifier not in rules.modifiers]
        if category.fixed_target and category.fixed_target not in [*PLAYERS, *content.outside]:
            errors.append(f"category {name}: fixed target {category.fixed_target} is not a known actor")
    for name, modifier in rules.modifiers.items():
        errors += [f"modifier {name}: bad effect key {key}"
                   for key in modifier if key != "p_success" and not is_category_key(key, start)]
    for event in rules.random_events:
        errors += [f"event {event.id}: bad effect key {key}"
                   for key in event.effects if not is_event_key(key, content, event.perpetrator)]
        if event.leadership_actor and event.leadership_actor not in PLAYERS:
            errors.append(f"event {event.id}: leadership_actor must be a player")
    errors += [f"missing category {name}" for name in REQUIRED_CATEGORIES if name not in rules.categories]

    for arena in ARENAS:
        thresholds = rules.thresholds.get(arena)
        if thresholds is None:
            errors.append(f"no thresholds for {arena}")
        elif not thresholds.major_war > thresholds.armed_conflict > thresholds.unstable_calm:
            errors.append(f"thresholds out of order for {arena}")

    for watcher in PLAYERS:
        errors += [f"intel missing for {watcher} watching {actor}"
                   for actor in PLAYERS if actor != watcher and actor not in rules.intel.get(watcher, {})]
    for first in PLAYERS:
        errors += [f"trust missing for {'|'.join(sorted((first, second)))}"
                   for second in PLAYERS if first < second and "|".join(sorted((first, second))) not in start.trust]

    for actor_id, actor in content.outside.items():
        if actor.posture not in actor.postures:
            errors.append(f"{actor_id}: posture {actor.posture} is not in its postures")
        errors += [f"{actor_id}: can_propose posture {posture} is not in its postures"
                   for posture in actor.can_propose if posture not in actor.postures]

    for entry in content.calendar:
        if not start.start_date <= entry.date < start.start_date + YEAR:
            errors.append(f"calendar entry '{entry.event}' on {entry.date} is outside the year")
        if entry.type == "election" and entry.actor not in PLAYERS:
            errors.append(f"calendar entry '{entry.event}': an election must name a player")

    for where, text in prompt_texts(content).items():
        if words := find_forbidden_words(text):
            errors.append(f"forbidden word {', '.join(words)} in {where}")
    return errors
