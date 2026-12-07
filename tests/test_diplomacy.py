from sim.diplomacy import (add_outside_proposal, apply_agreement_effects, apply_offer_answers, apply_responses,
                           apply_violations, expire_offers, register_offers)
from sim.resolve import ResolvedAction
from sim.schemas import PLAYERS, Offer, OfferAnswer, OutsideProposal, Response, Transfer
from sim.state import Agreement

ACTORS = set(PLAYERS) | {"us", "hezbollah"}


def offer(**changes):
    base = dict(to=["pa"], terms="Joint security talks", kinds=["security"], arenas=["west_bank"], channel="direct")
    return Offer(**(base | changes))


def violation(actor, agreement_id, target="pa"):
    return ResolvedAction(id=f"t02-{actor}-1", actor=actor, action="Raid", target=target, covert=False, category="other",
                          scale="small", p_success=1, arena="west_bank", breaks_agreement=agreement_id, cameo="010",
                          goldstein=0, score=0, success=True)


def agreement(**changes):
    base = dict(id="a01-1", parties=["israel", "pa"], terms="Security coordination", kinds=["security"],
                arenas=["west_bank"], formed_turn=1, start_turn=2, origin="player")
    return Agreement(**(base | changes))


def transfer(**changes):
    base = dict(giver="israel", receiver="pa", item="money_musd", amount=10)
    return Transfer(**(base | changes))


def test_bad_transfers_dropped(state, content):  # review C3
    bad = [transfer(amount=-100000), transfer(giver="hamas"), transfer(item="gold"), transfer(amount=float("inf")),
           transfer(item="hostages")]
    offers, warnings = register_offers(state, "israel", [offer(transfers=[*bad, transfer()])], 1, content.rules, ACTORS)
    assert offers[0].transfers == [transfer()] and len(warnings) == 5


def test_outside_gifts_capped(state, content):  # review C3
    gift = transfer(giver="us", receiver="israel", amount=1e9)
    offers, warnings = register_offers(state, "israel", [offer(to=["us"], kinds=["supply"], arenas=["regional"],
                                                               transfers=[gift])], 1, content.rules, ACTORS)
    assert offers[0].transfers[0].amount == content.rules.outside_gift_caps["money_musd"] and len(warnings) == 1


def test_outside_proposal_transfers_checked(state, content):  # review C3
    proposal = OutsideProposal(actor="us", to=["israel", "hamas"], terms="Truce", kinds=["ceasefire"], arenas=["gaza"],
                               transfers=[transfer(giver="us", receiver="israel", item="munitions.interceptors", amount=1e9),
                                          transfer(giver="pa", receiver="hamas")])
    pending, warnings = add_outside_proposal(state, proposal, 1, content.rules)
    assert [t.amount for t in pending.transfers] == [content.rules.outside_gift_caps["munitions"]] and len(warnings) == 2


def test_offer_id_and_pending(state, content):
    offers, warnings = register_offers(state, "hamas", [offer(), offer(terms="Unity talks")], 1, content.rules, ACTORS)
    assert [o.id for o in offers] == ["o01-hamas-1", "o01-hamas-2"]
    assert state.offers == offers and offers[0].origin == "player" and warnings == []


def test_israel_hamas_direct_is_rerouted(state, content):  # Review Focus 3
    offers, warnings = register_offers(state, "israel", [offer(to=["hamas"])], 1, content.rules, ACTORS)
    assert offers[0].channel == "egypt" and len(warnings) == 1


def test_mediator_channel_is_kept(state, content):
    offers, warnings = register_offers(state, "israel", [offer(to=["hamas"], channel="qatar")], 1, content.rules, ACTORS)
    assert offers[0].channel == "qatar" and warnings == []


def test_unknown_recipient_dropped(state, content):
    offers, warnings = register_offers(state, "pa", [offer(to=["atlantis"])], 1, content.rules, ACTORS)
    assert offers == [] and state.offers == [] and len(warnings) == 1
    offers, _ = register_offers(state, "pa", [offer(to=["israel", "atlantis"])], 1, content.rules, ACTORS)
    assert offers[0].to == ["israel"]


def test_acceptance_forms_agreement_next_turn(state, content):
    register_offers(state, "israel", [offer()], 1, content.rules, ACTORS)
    formed, _, warnings = apply_responses(state, "pa", [Response(offer_id="o01-israel-1", decision="accept")], 2, content.rules)
    assert formed[0].id == "a02-1" and formed[0].start_turn == 3 and formed[0].formed_turn == 2
    assert formed[0].parties == ["israel", "pa"] and formed[0].origin == "player"
    assert state.agreements == formed and state.offers == [] and warnings == []


def test_multi_party_needs_everyone(state, content):
    register_offers(state, "israel", [offer(to=["pa", "hamas"], channel="egypt")], 1, content.rules, ACTORS)
    formed, _, _ = apply_responses(state, "pa", [Response(offer_id="o01-israel-1", decision="accept")], 2, content.rules)
    assert formed == [] and state.offers[0].accepted_by == ["pa"]
    formed, _, _ = apply_responses(state, "hamas", [Response(offer_id="o01-israel-1", decision="accept")], 2, content.rules)
    assert formed[0].parties == ["israel", "pa", "hamas"]


def test_bad_responses_only_warn(state, content):  # Review Focus 3
    register_offers(state, "israel", [offer()], 1, content.rules, ACTORS)
    responses = [Response(offer_id="o09-x-1", decision="accept"), Response(offer_id="o01-israel-1", decision="accept")]
    formed, _, warnings = apply_responses(state, "hamas", responses, 2, content.rules)
    assert formed == [] and len(state.offers) == 1
    assert warnings == ["hamas answered unknown offer o09-x-1", "hamas answered offer o01-israel-1 that was not sent to it"]


def test_reject_removes_offer(state, content):
    register_offers(state, "israel", [offer()], 1, content.rules, ACTORS)
    apply_responses(state, "pa", [Response(offer_id="o01-israel-1", decision="reject")], 2, content.rules)
    assert state.offers == [] and state.agreements == []


def test_counter_creates_offer(state, content):
    register_offers(state, "israel", [offer()], 1, content.rules, ACTORS)
    _, counters, _ = apply_responses(state, "pa", [Response(offer_id="o01-israel-1", decision="counter",
                                                            counter_terms="Talks plus a settlement freeze")], 2, content.rules)
    assert [o.id for o in state.offers] == ["o02-pa-c1"] and counters == state.offers
    assert counters[0].sender == "pa" and counters[0].to == ["israel"]
    assert counters[0].terms == "Talks plus a settlement freeze" and counters[0].kinds == ["security"] and counters[0].transfers == []


def test_offer_expires(state, content):
    register_offers(state, "israel", [offer()], 1, content.rules, ACTORS)
    assert expire_offers(state, 2, content.rules) == [] and len(state.offers) == 1
    assert expire_offers(state, 3, content.rules) == ["o01-israel-1"] and state.offers == []


def test_outside_proposal(state, content):
    proposal = OutsideProposal(actor="us", to=["israel", "hamas"], terms="Ceasefire", kinds=["ceasefire"], arenas=["gaza"])
    pending, _ = add_outside_proposal(state, proposal, 1, content.rules)
    assert pending.id == "o01-us-p" and pending.origin == "outside" and pending.guarantors == ["us"]
    apply_responses(state, "israel", [Response(offer_id="o01-us-p", decision="accept")], 2, content.rules)
    formed, _, _ = apply_responses(state, "hamas", [Response(offer_id="o01-us-p", decision="accept")], 2, content.rules)
    assert formed[0].parties == ["israel", "hamas"] and formed[0].guarantors == ["us"] and formed[0].origin == "outside"


def test_outside_actor_answers_offer(state, content):
    register_offers(state, "israel", [offer(to=["us"], kinds=["supply"], arenas=["regional"])], 1, content.rules, ACTORS)
    formed, _, warnings = apply_offer_answers(state, [OfferAnswer(offer_id="o01-israel-1", actor="us", decision="accept")], 1, content.rules)
    assert formed[0].parties == ["israel", "us"] and formed[0].start_turn == 2 and warnings == []


def test_violations_penalize_then_end(state, content):
    state.agreements = [agreement()]
    assert apply_violations(state, [violation("israel", "a01-1")], content.rules, 2) == ["a01-1"]
    assert state.books["israel"].standing == 35 and state.trust["israel|pa"] == 15
    assert state.agreements[0].status == "active" and state.agreements[0].violations == [2]
    apply_violations(state, [violation("israel", "a01-1")], content.rules, 3)
    assert state.agreements[0].status == "ended"


def test_violations_need_a_party_and_an_agreement_in_force(state, content):
    state.agreements = [agreement(start_turn=5)]
    assert apply_violations(state, [violation("israel", "a01-1")], content.rules, 2) == []
    state.agreements = [agreement()]
    assert apply_violations(state, [violation("hamas", "a01-1")], content.rules, 2) == []
    assert state.books["hamas"].standing == 30


def test_transfers_at_start_turn(state, content):
    state.agreements = [agreement(parties=["israel", "hamas"], start_turn=3, transfers=[
        Transfer(giver="us", receiver="israel", item="munitions.interceptors", amount=100),
        Transfer(giver="israel", receiver="hamas", item="prisoners", amount=100)])]
    apply_agreement_effects(state, content.rules, 2)
    assert state.books["israel"].munitions["interceptors"] == 500
    apply_agreement_effects(state, content.rules, 3)
    assert state.books["israel"].munitions["interceptors"] == 600 and state.shared["prisoners_held"] == 8900
    apply_agreement_effects(state, content.rules, 4)
    assert state.books["israel"].munitions["interceptors"] == 600 and state.shared["prisoners_held"] == 8900


def test_money_transfer_limited_to_what_giver_has(state, content):
    state.agreements = [agreement(parties=["hamas", "pa"], start_turn=2, transfers=[
        Transfer(giver="hamas", receiver="pa", item="money_musd", amount=80)])]
    apply_agreement_effects(state, content.rules, 2)
    assert state.books["hamas"].money_musd == 0 and state.books["pa"].money_musd == 150


def test_ongoing_aid_and_trust(state, content):
    state.agreements = [agreement(parties=["israel", "hamas"], kinds=["aid"], arenas=["gaza"], start_turn=3, transfers=[
        Transfer(giver="israel", receiver="hamas", item="aid_trucks_per_day", amount=200)])]
    apply_agreement_effects(state, content.rules, 3)
    apply_agreement_effects(state, content.rules, 4)
    assert state.shared["gaza_humanitarian"] == 38 and state.trust["hamas|israel"] == 7
