import math

from sim.resolve import ResolvedAction
from sim.rules import Rules
from sim.schemas import PLAYERS, Offer, OfferAnswer, OutsideProposal, Response, Transfer
from sim.state import Agreement, GameState, PendingOffer, change_books, change_shared, pair_key


TRANSFER_ITEMS = {"money_musd", "hostages", "prisoners", "aid_trucks_per_day"}
HOLDERS = {"hostages": "hamas", "prisoners": "israel"}


def transfer_problem(transfer: Transfer, parties: set[str]) -> str | None:
    if not math.isfinite(transfer.amount) or transfer.amount <= 0:
        return f"amount {transfer.amount:g} is not a positive number"
    if transfer.item not in TRANSFER_ITEMS and not (transfer.item.startswith("munitions.") and transfer.item != "munitions."):
        return f"unknown item {transfer.item}"
    if transfer.giver not in parties or transfer.receiver not in parties or transfer.giver == transfer.receiver:
        return f"{transfer.giver} and {transfer.receiver} are not two parties to the deal"
    if transfer.item in HOLDERS and transfer.giver != HOLDERS[transfer.item]:
        return f"only {HOLDERS[transfer.item]} can hand over {transfer.item}"
    return None


def check_transfers(state: GameState, transfers: list[Transfer], parties: set[str], rules: Rules,
                    sender: str) -> tuple[list[Transfer], list[str]]:
    kept, warnings = [], []
    for transfer in transfers:
        if problem := transfer_problem(transfer, parties):
            warnings.append(f"{sender}: transfer dropped, {problem}")
            continue
        cap = rules.outside_gift_caps.get("munitions" if transfer.item.startswith("munitions.") else transfer.item)
        if transfer.giver not in state.books and cap is not None and transfer.amount > cap:
            warnings.append(f"{sender}: {transfer.giver} gift of {transfer.amount:g} {transfer.item} capped at {cap:g}")
            transfer = transfer.model_copy(update={"amount": cap})
        kept.append(transfer)
    return kept, warnings


def needs_mediator(sender: str, recipients: list[str], rules: Rules) -> bool:
    direct = {frozenset(pair) for pair in rules.direct_channels}
    return sender in PLAYERS and any(
        recipient in PLAYERS and frozenset((sender, recipient)) not in direct for recipient in recipients)


def register_offers(state: GameState, sender: str, offers: list[Offer], turn: int, rules: Rules,
                    known_actors: set[str]) -> tuple[list[PendingOffer], list[str]]:
    registered, warnings = [], []
    for offer in offers:
        warnings += [f"{sender} made an offer to unknown actor {name}" for name in offer.to if name not in known_actors]
        recipients = [name for name in offer.to if name in known_actors and name != sender]
        if not recipients:
            continue
        channel = offer.channel
        if needs_mediator(sender, recipients, rules) and channel not in rules.mediators:
            warnings.append(f"{sender} offer to {', '.join(recipients)} cannot go via {channel}; sent via {rules.mediators[0]}")
            channel = rules.mediators[0]
        transfers, transfer_warnings = check_transfers(state, offer.transfers, {sender, *recipients, *offer.guarantors},
                                                       rules, sender)
        warnings += transfer_warnings
        pending = PendingOffer(id=f"o{turn:02d}-{sender}-{len(registered) + 1}", sender=sender, to=recipients,
                               terms=offer.terms, kinds=offer.kinds, arenas=offer.arenas, transfers=transfers,
                               guarantors=offer.guarantors, channel=channel, turn=turn, origin="player")
        state.offers.append(pending)
        registered.append(pending)
    return registered, warnings


def add_outside_proposal(state: GameState, proposal: OutsideProposal, turn: int,
                         rules: Rules) -> tuple[PendingOffer, list[str]]:
    transfers, warnings = check_transfers(state, proposal.transfers, {proposal.actor, *proposal.to}, rules, proposal.actor)
    pending = PendingOffer(id=f"o{turn:02d}-{proposal.actor}-p", sender=proposal.actor, to=proposal.to,
                           terms=proposal.terms, kinds=proposal.kinds, arenas=proposal.arenas,
                           transfers=transfers, guarantors=[proposal.actor], channel=proposal.actor,
                           turn=turn, origin="outside")
    state.offers.append(pending)
    return pending, warnings


def form_agreement(state: GameState, offer: PendingOffer, turn: int) -> Agreement:
    formed_this_turn = sum(1 for agreement in state.agreements if agreement.formed_turn == turn)
    parties = offer.to if offer.origin == "outside" else [offer.sender, *offer.to]
    agreement = Agreement(id=f"a{turn:02d}-{formed_this_turn + 1}", parties=parties, guarantors=offer.guarantors,
                          terms=offer.terms, kinds=offer.kinds, arenas=offer.arenas, transfers=offer.transfers,
                          formed_turn=turn, start_turn=turn + 1, origin=offer.origin)
    state.agreements.append(agreement)
    return agreement


def answer_offers(state: GameState, answers: list[tuple[str, str, str, str | None]],
                  turn: int) -> tuple[list[Agreement], list[PendingOffer], list[str]]:
    formed, counters, warnings = [], [], []
    for responder, offer_id, decision, counter_terms in answers:
        offer = next((pending for pending in state.offers if pending.id == offer_id), None)
        if offer is None:
            warnings.append(f"{responder} answered unknown offer {offer_id}")
            continue
        if responder not in offer.to:
            warnings.append(f"{responder} answered offer {offer_id} that was not sent to it")
            continue
        if decision == "accept":
            if responder not in offer.accepted_by:
                offer.accepted_by.append(responder)
            if set(offer.accepted_by) >= set(offer.to):
                state.offers.remove(offer)
                formed.append(form_agreement(state, offer, turn))
            continue
        state.offers.remove(offer)
        if decision == "counter":
            counter = PendingOffer(id=f"o{turn:02d}-{responder}-c{len(counters) + 1}", sender=responder,
                                   to=[offer.sender, *(name for name in offer.to if name != responder)],
                                   terms=counter_terms or offer.terms, kinds=offer.kinds, arenas=offer.arenas,
                                   channel=offer.channel, turn=turn, origin="player")
            state.offers.append(counter)
            counters.append(counter)
    return formed, counters, warnings


def apply_responses(state: GameState, responder: str, responses: list[Response], turn: int,
                    rules: Rules) -> tuple[list[Agreement], list[PendingOffer], list[str]]:
    return answer_offers(state, [(responder, response.offer_id, response.decision, response.counter_terms)
                                 for response in responses], turn)


def apply_offer_answers(state: GameState, answers: list[OfferAnswer], turn: int,
                        rules: Rules) -> tuple[list[Agreement], list[PendingOffer], list[str]]:
    return answer_offers(state, [(answer.actor, answer.offer_id, answer.decision, answer.counter_terms)
                                 for answer in answers], turn)


def change_trust(state: GameState, first: str, second: str, amount: float) -> None:
    key = pair_key(first, second)
    if key in state.trust:
        state.trust[key] = min(100.0, max(0.0, state.trust[key] + amount))


def apply_violations(state: GameState, resolved: list[ResolvedAction], rules: Rules, turn: int) -> list[str]:
    violated = []
    for action in resolved:
        agreement = next((agreement for agreement in state.agreements
                          if agreement.id == action.breaks_agreement and agreement.status == "active"
                          and agreement.start_turn <= turn and action.actor in agreement.parties), None)
        if agreement is None:
            continue
        agreement.violations.append(turn)
        if action.actor in state.books:
            change_books(state, action.actor, "standing", -rules.violation_standing_penalty)
        for party in agreement.parties:
            if party != action.actor:
                change_trust(state, action.actor, party, -rules.violation_trust_penalty)
        if len(agreement.violations) >= rules.ended_after_violations:
            agreement.status = "ended"
        violated.append(agreement.id)
    return violated


def expire_offers(state: GameState, turn: int, rules: Rules) -> list[str]:
    expired = [offer.id for offer in state.offers if turn - offer.turn >= rules.offer_expiry_turns]
    state.offers = [offer for offer in state.offers if offer.id not in expired]
    return expired


def execute_transfer(state: GameState, transfer: Transfer) -> list[str]:
    if transfer.item == "money_musd" or transfer.item.startswith("munitions."):
        amount = transfer.amount
        if transfer.giver in state.books:
            amount = -change_books(state, transfer.giver, transfer.item, -amount)
        if transfer.receiver in state.books:
            change_books(state, transfer.receiver, transfer.item, amount)
        return [] if amount >= transfer.amount else [f"{transfer.giver} could give only {amount:g} of {transfer.amount:g} {transfer.item}"]
    if transfer.item == "hostages":
        change_shared(state, "hostages_held", -transfer.amount)
    elif transfer.item == "prisoners":
        change_shared(state, "prisoners_held", -transfer.amount)
    elif transfer.item != "aid_trucks_per_day":
        return [f"unknown transfer item {transfer.item}"]
    return []


def apply_agreement_effects(state: GameState, rules: Rules, turn: int) -> list[str]:
    warnings = []
    for agreement in state.agreements:
        if agreement.status != "active" or agreement.start_turn > turn:
            continue
        if agreement.start_turn == turn:
            for transfer in agreement.transfers:
                warnings += execute_transfer(state, transfer)
        players = [party for party in agreement.parties if party in PLAYERS]
        for index, first in enumerate(players):
            for second in players[index + 1:]:
                change_trust(state, first, second, rules.trust_gain_per_turn)
        trucks = sum(transfer.amount for transfer in agreement.transfers if transfer.item == "aid_trucks_per_day")
        if trucks:
            change_shared(state, "gaza_humanitarian", trucks / 100 * rules.humanitarian_per_100_trucks)
    return warnings
