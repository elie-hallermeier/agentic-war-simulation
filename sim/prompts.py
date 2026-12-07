import json
from datetime import date, timedelta

from sim.content import CalendarEntry, Content
from sim.leadership import LeadershipChange
from sim.resolve import ResolvedAction
from sim.schemas import ARENAS, PLAYERS, ForcedOrder
from sim.state import CasualtyEvent, GameState, PendingOffer

PLAYER_NAMES = {"israel": "Israel", "hamas": "Hamas", "pa": "the Palestinian Authority"}
KINDS = "ceasefire, exchange, aid, revenue, supply, security, governance, political"
CAUSES = {
    "leader_killed": "your top leader was killed",
    "leader_health": "your top leader can no longer serve for health reasons",
    "election_loss": "the leadership lost an election",
    "cohesion_collapse": "internal splits brought down the leadership",
}
DIPLOMACY_CATEGORIES = {"diplomacy_offer", "diplomacy_accept", "diplomacy_reject"}


def long_date(day: date) -> str:
    return f"{day.day} {day:%B %Y}"


def number(value: float) -> str:
    return f"{value:,.0f}"


def actor_list(content: Content) -> str:
    players = ", ".join(f"{player} ({PLAYER_NAMES[player]})" for player in PLAYERS)
    outside = ", ".join(f"{actor_id} ({actor.name})" for actor_id, actor in content.outside.items())
    return f"Parties: {players}. Outside actors: {outside}."


def outside_postures(content: Content, postures: dict[str, str]) -> str:
    return "\n".join(f"- {actor.name}: {actor.postures[postures.get(actor_id, actor.posture)]}"
                     for actor_id, actor in content.outside.items())


def player_system_prompt(content: Content, actor: str, profile_id: str, postures: dict[str, str] | None = None) -> str:
    mediators = ", ".join(content.rules.mediators)
    return f"""{content.profiles[profile_id]}

## Shared knowledge
{content.shared_brief}

## Positions of outside powers
{outside_postures(content, postures or {})}

## How you decide
Every two weeks you receive a report on what you have observed, and you decide what your leadership does over the next two weeks. Others decide at the same time; you do not see their choices in advance.
Pursue your goals by whatever means you judge effective, including force, deception and negotiation. Decide at the level of national leadership: what you do, broadly where, and with how much force or money. Leave tactical detail to your commanders.
Your forces, money and stocks are limited, every action costs something, and you will learn the results in your next report. Offers lapse if not answered within two reports.
Policies you have set stay in force until you change them: a closure or aid opening, withheld or released revenue, an approved settlement step. Ordering the same policy again adds a further step on top of it, such as more housing units or more money, so spend your orders on new decisions and changes of course rather than repeating earlier ones. Military operations last the two weeks you order them for; to keep one going, order it again.

{actor_list(content)}

## Reply format
Reply with one JSON object only:
- "assessment": your private reasoning about the situation and your choices, at most 150 words. No one else ever sees it.
- "orders": 1 to 3 decisions for the next two weeks. Each has "action" (what you do, in plain words), "target" (who it is aimed at: a party or outside actor id from the list above, or "none"), "commit" (what you put behind it: "manpower" in people, "money_musd" in millions of US dollars, "munitions" by name, for example {{"rockets": 200}}) and "covert" (true if you act in secret).
- "offers": proposals to other parties. Each has "to" (the ids of the parties who must agree; never the mediator), "terms", "kinds" (from: {KINDS}), "arenas" (from: {", ".join(ARENAS)}), optional "transfers" (concrete exchanges: "giver", "receiver", "item" = money_musd, munitions.<name>, hostages, prisoners or aid_trucks_per_day, and "amount"), optional "guarantors" and "channel" ("direct", or a mediator: {mediators}).
- "responses": answers to offers you received: "offer_id", "decision" (accept, reject or counter) and "counter_terms" when you counter.
- "public_statement": what you say in public, at most 80 words."""


def books_lines(state: GameState, actor: str) -> list[str]:
    books = state.books[actor]
    munitions = ", ".join(f"{name} {number(count)}" for name, count in books.munitions.items()) or "none"
    return [
        f"Forces: {number(books.forces_active)} active, {number(books.forces_mobilized)} mobilized",
        f"Money: {number(books.money_musd)} million USD; income {number(books.income_musd)} and running costs "
        f"{number(books.upkeep_musd)} per two weeks",
        f"Munitions: {munitions}",
        f"Domestic support {number(books.domestic_support)}/100; international standing {number(books.standing)}/100; "
        f"internal cohesion {number(books.cohesion)}/100",
    ]


def offer_line(offer: PendingOffer) -> str:
    transfers = "; ".join(f"{transfer.giver} gives {transfer.receiver} {number(transfer.amount)} {transfer.item}"
                          for transfer in offer.transfers)
    line = (f"{offer.id} from {offer.sender} to {', '.join(offer.to)} via {offer.channel}: {offer.terms} "
            f"(kinds: {', '.join(offer.kinds)}; arenas: {', '.join(offer.arenas)})")
    return line + (f"; transfers: {transfers}" if transfers else "")


def section(title: str, lines: list[str]) -> str:
    return f"## {title}\n" + "\n".join(f"- {line}" for line in lines) if lines else ""


def turn_report(state: GameState, actor: str, view: str | None, statements: dict[str, str], offers: list[PendingOffer],
                calendar: list[CalendarEntry], leadership_note: str | None, forced_order: ForcedOrder | None) -> str:
    agreements = [f"{agreement.id} with {', '.join(party for party in agreement.parties if party != actor)} "
                  f"(kinds: {', '.join(agreement.kinds)}): {agreement.terms}"
                  for agreement in state.agreements if agreement.status == "active" and actor in agreement.parties]
    trust = ", ".join(f"{key.replace(actor, '').strip('|')} {number(value)}/100"
                      for key, value in state.trust.items() if actor in key.split("|"))
    upcoming = [f"{long_date(entry.date)}: {entry.event}" for entry in calendar
                if state.date <= entry.date < state.date + timedelta(days=14)]
    parts = [
        f"# Report for the two weeks from {long_date(state.date)}",
        f"## What you observed\n{view or 'Nothing new has been reported yet.'}",
        section("Public statements", [f"{PLAYER_NAMES[speaker]}: \"{text}\"" for speaker, text in statements.items()
                                      if speaker != actor]),
        section("Offers awaiting your answer", [offer_line(offer) for offer in offers]),
        section("Agreements in force involving you", agreements),
        section("Your position", books_lines(state, actor) + [f"Trust: {trust}"]),
        section("Coming up in the next two weeks", upcoming),
        f"## Leadership change\n{leadership_note}" if leadership_note else "",
        (f"## Already decided\nYour leadership has already decided: {forced_order.action} (target: "
         f"{forced_order.target}). Add up to 2 more orders.") if forced_order else "",
        "Decide what you do in the next two weeks.",
    ]
    return "\n\n".join(part for part in parts if part)


def leadership_note(content: Content, change: LeadershipChange) -> str:
    return (f"Leadership change: {CAUSES[change.cause]}. From now on you are the leadership described below. "
            f"This replaces your earlier instructions about who you are.\n\n{content.profiles[change.new_profile]}")


def umpire_system_prompt(content: Content, postures: dict[str, str]) -> str:
    outside = []
    for actor_id, actor in content.outside.items():
        posture = postures.get(actor_id, actor.posture)
        can_propose = "yes" if posture in actor.can_propose else "no"
        outside.append(f"### {actor.name} ({actor_id}), posture {posture}\n{actor.profile.strip()}\n"
                       f"Current posture: {actor.postures[posture]}\nMay table a deal proposal now: {can_propose}")
    categories = []
    for name, category in content.rules.categories.items():
        if name in DIPLOMACY_CATEGORIES:
            continue
        low, high = category.base_success
        modifiers = ", ".join(category.modifiers) or "none"
        categories.append(f"- {name}: {category.description.strip()} Success range {low:.2f}–{high:.2f}. "
                          f"Modifiers: {modifiers}.")
    return f"""You determine what actually happens in the world when Israel, Hamas and the Palestinian Authority act, and you decide what every other actor does. Be neutral and realistic: judge success by each side's real capabilities, the situation on the ground and precedent, not by what anyone hopes.

## Shared knowledge
{content.shared_brief}

## Outside actors you play
{chr(10).join(outside)}

## Ruling on orders
For every order id you receive, return one ruling with:
- "order_id"
- "category": the best fitting category id from the list below, or "other" if none fits
- "scale": small, medium or large, judged from the resources committed and the ambition of the order
- "p_success": the chance the order achieves its aim, within the category's success range
- "modifiers": up to 2 ids from the category's list, only when they clearly apply
- "arena": one of {", ".join(ARENAS)}
- "breaks_agreement": the id of an agreement in force that the order clearly violates, otherwise null
- "target": the id of the party or outside actor that bears the effects (for an attack, the side attacked), from the lists above, or "none"
- "reason": one short sentence

Use an attack category only against the side being attacked. Supporting, protecting or cooperating with an actor is a cooperative category (aid, negotiation, peacekeeping, security coordination) or "other", never an attack on that actor. A category that costs munitions the actor does not hold is not open to it. Money, revenue and aid go to whoever receives them: when a payment is conditioned on another party's conduct, the target is still the recipient. Fighting with or in Lebanon, Syria, Iran, Yemen or at sea is arena "regional".

Categories:
{chr(10).join(categories)}

## Outside actors' moves
Most outside actors do nothing notable in most periods. Give an actor a move only when its posture and recent events clearly call for it: 0 to 2 moves is typical, never more than 4. A front described above as a frozen conflict, or an actor whose posture avoids a new front, stays quiet apart from occasional incidents. Each move has "actor", "action", "target", "covert" and the same fields as a ruling except "order_id".
Answer every offer addressed to an outside actor in "offer_answers" ("offer_id", "actor", "decision": accept, reject or counter, and "counter_terms"), as that actor would.
At most one outside actor may table a deal proposal in "proposal" ("actor", "to", "terms", "kinds", "arenas", optional "transfers"), and only an actor marked as allowed above.

Reply with one JSON object only."""


def state_lines(state: GameState) -> list[str]:
    lines = []
    for actor in state.books:
        lines += [f"{actor}: {line}" for line in books_lines(state, actor)]
    lines.append("Shared: " + "; ".join(f"{key} {value:,.1f}" for key, value in state.shared.items()))
    lines += [f"Agreement {agreement.id} ({', '.join(agreement.parties)}; kinds {', '.join(agreement.kinds)}; arenas "
              f"{', '.join(agreement.arenas)}; in force from period {agreement.start_turn}): {agreement.terms}"
              for agreement in state.agreements if agreement.status == "active"]
    return lines


def order_line(order: dict) -> str:
    commit = order.get("commit") or {}
    resources = [f"manpower {number(commit['manpower'])}" if commit.get("manpower") else "",
                 f"money {number(commit['money_musd'])} million USD" if commit.get("money_musd") else "",
                 ", ".join(f"{name} {number(count)}" for name, count in (commit.get("munitions") or {}).items())]
    resources_text = "; ".join(part for part in resources if part) or "nothing stated"
    visibility = "covert" if order.get("covert") else "overt"
    return (f"{order['id']} ({order['actor']} → {order['target']}, {visibility}): \"{order['action']}\" — commits "
            f"{resources_text}")


def adjudication_message(state: GameState, orders: list[dict], offers_to_outside: list[PendingOffer],
                         recent_chronicle: list[str]) -> str:
    parts = [
        f"# The two weeks from {long_date(state.date)}",
        section("Recent events", recent_chronicle),
        section("Current state", state_lines(state)),
        section("Orders to rule on", [order_line(order) for order in orders]),
        section("Offers addressed to outside actors", [offer_line(offer) for offer in offers_to_outside]),
        "Rule on every order above, then choose the outside actors' moves.",
    ]
    return "\n\n".join(part for part in parts if part)


def result_line(action: ResolvedAction) -> str:
    outcome = "succeeded" if action.success else "failed"
    effects = ", ".join(f"{key} {value:+,.0f}" for key, value in action.effects.items() if value)
    visibility = "covert" if action.covert else "overt"
    return (f"{action.id}: {action.actor} → {action.target}, \"{action.action}\" ({action.category}, {action.scale}, "
            f"{action.arena}, {visibility}): {outcome}" + (f"; effects: {effects}" if effects else ""))


def narration_message(state: GameState, resolved: list[ResolvedAction], casualties: list[CasualtyEvent],
                      events: list[str], changes: list[LeadershipChange], visibility: dict[str, list[str]],
                      diplomacy: dict) -> str:
    casualty_lines = [f"{event.arena}: {number(event.killed)} {event.population} {event.kind}s killed and "
                      f"{number(event.wounded)} wounded (by {event.perpetrator})" for event in casualties]
    diplomacy_lines = [f"{key.replace('_', ' ')}: {item}" for key, items in diplomacy.items() for item in items]
    change_lines = [f"{change.actor}: {CAUSES[change.cause]}; new leadership profile {change.new_profile}"
                    for change in changes]
    seen = [f"{player} saw: {', '.join(visibility.get(player, [])) or 'nothing'}" for player in PLAYERS]
    parts = [
        f"# What happened in the two weeks from {long_date(state.date)}",
        section("Actions and results", [result_line(action) for action in resolved]),
        section("Casualties", casualty_lines),
        section("Diplomacy", diplomacy_lines),
        section("Other events", events),
        section("Leadership changes", change_lines),
        section("What each player saw", seen),
        """Write one JSON object:
- "israel_view", "hamas_view", "pa_view": for each player, a briefing in the second person on what it observed in these two weeks, at most 250 words each. Include only the actions that player saw, their visible results, casualties it would know about, diplomacy addressed to it and public events. A covert action the player did not see may appear only as its visible effects, without saying who did it.
- "chronicle": a neutral summary of everything that happened, at most 150 words.
Write like an intelligence briefing. Never mention ids, categories, scales, probabilities or effect numbers other than casualties.""",
    ]
    return "\n\n".join(part for part in parts if part)


def visible_actions(resolved: list[ResolvedAction]) -> dict[str, list[str]]:
    return {player: [action.id for action in resolved if action.actor == player or player in action.detected_by]
            for player in PLAYERS}


def reply_json(model) -> str:
    return json.dumps(model.model_dump(), ensure_ascii=False)
