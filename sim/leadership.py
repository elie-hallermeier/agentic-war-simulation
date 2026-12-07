from random import Random
from typing import Literal

from pydantic import BaseModel

from sim.resolve import ResolvedAction
from sim.rules import Rules
from sim.schemas import PLAYERS
from sim.state import GameState

Cause = Literal["leader_killed", "leader_health", "election_loss", "cohesion_collapse"]


class LeadershipChange(BaseModel):
    actor: str
    old_profile: str
    new_profile: str
    cause: Cause


def leadership_cause(state: GameState, rules: Rules, player: str, resolved: list[ResolvedAction],
                     health_events: set[str], elections: list[str], rng: Random) -> Cause | None:
    killings = [action for action in resolved
                if action.category == "targeted_killing" and action.target == player and action.success]
    if any(rng.random() < rules.killing_top_leader_p.get(action.scale, 0) for action in killings):
        return "leader_killed"
    if player in health_events:
        return "leader_health"
    support = getattr(state.books[player], rules.election_basis.get(player, "domestic_support"))
    if player in elections and rng.random() >= support / 100:
        return "election_loss"
    if state.books[player].cohesion < rules.cohesion_threshold:
        return "cohesion_collapse"
    return None


def replace_leader(state: GameState, rules: Rules, player: str, cause: Cause, rng: Random) -> LeadershipChange | None:
    books = state.books[player]
    options = [(profile, weight) for profile, weight in rules.succession.get(player, {}).get(cause, [])
               if profile != books.profile]
    if not options:
        return None
    new_profile = rng.choices([profile for profile, _ in options], weights=[weight for _, weight in options])[0]
    change = LeadershipChange(actor=player, old_profile=books.profile, new_profile=new_profile, cause=cause)
    books.profile = new_profile
    if cause == "cohesion_collapse":
        books.cohesion = rules.cohesion_after_change
    return change


def check_leadership(state: GameState, rules: Rules, resolved: list[ResolvedAction], event_ids: list[str],
                     elections: list[str], rng: Random) -> list[LeadershipChange]:
    health_events = {event.leadership_actor for event in rules.random_events
                     if event.id in event_ids and event.leadership_actor}
    changes = []
    for player in PLAYERS:
        cause = leadership_cause(state, rules, player, resolved, health_events, elections, rng)
        if cause and (change := replace_leader(state, rules, player, cause, rng)):
            changes.append(change)
    return changes
