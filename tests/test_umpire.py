import json

from sim.agents import Umpire, check_adjudication
from sim.llm import LLMClient
from sim.schemas import Adjudication, OfferAnswer, OutsideMove, OutsideProposal, Ruling
from sim.state import Agreement, PendingOffer
from tests.fakes import scripted_send

IDS = ["t01-israel-1", "t01-pa-1"]
ORDERS = [{"id": "t01-israel-1", "actor": "israel", "action": "Strike", "target": "hamas", "commit": {}, "covert": False},
          {"id": "t01-pa-1", "actor": "pa", "action": "Arrest militants", "target": "hamas", "commit": {}, "covert": False}]


def ruling(**changes):
    base = dict(order_id="t01-israel-1", category="other", scale="small", p_success=0.5, arena="gaza", reason="Routine.")
    return Ruling(**(base | changes))


def move(actor="us", **changes):
    base = dict(actor=actor, action="Statement", target="israel", category="other", scale="small", p_success=0.5,
                arena="regional", reason="Routine.")
    return OutsideMove(**(base | changes))


def adjudication(*rulings, **changes):
    return Adjudication(rulings=list(rulings) or [ruling(), ruling(order_id="t01-pa-1")], **changes)


def with_proposal(actor):
    return adjudication(proposal=OutsideProposal(actor=actor, to=["israel", "hamas"], terms="Truce", kinds=["ceasefire"],
                                                 arenas=["gaza"]))


def check(content, state, adj, outside_offer_ids=frozenset()):
    return check_adjudication(adj, IDS, content, state, set(outside_offer_ids))


def test_complete_rulings_pass_unchanged(content, state):
    adj, warnings, missing = check(content, state, adjudication())
    assert adj == adjudication() and warnings == [] and missing == []


def test_duplicate_and_unknown_rulings_dropped(content, state):
    adj, warnings, missing = check(content, state, adjudication(
        ruling(), ruling(p_success=0.7), ruling(order_id="t09-x-1"), ruling(order_id="t01-pa-1")))
    assert [r.order_id for r in adj.rulings] == IDS and adj.rulings[0].p_success == 0.5
    assert len(warnings) == 2 and missing == []


def test_missing_ruling_reported(content, state):
    _, _, missing = check(content, state, adjudication(ruling()))
    assert missing == ["t01-pa-1"]


def test_unknown_category_becomes_other(content, state):
    adj, warnings, _ = check(content, state, adjudication(ruling(category="naval_blockade"), ruling(order_id="t01-pa-1",
                                                          category="diplomacy_offer")))
    assert [r.category for r in adj.rulings] == ["other", "other"] and len(warnings) == 2


def test_p_success_clamped(content, state):
    adj, _, _ = check(content, state, adjudication(ruling(category="airstrikes", p_success=1.0),
                                                   ruling(order_id="t01-pa-1", category="airstrikes", p_success=0.1)))
    assert [r.p_success for r in adj.rulings] == [0.9, 0.3]


def test_modifiers_filtered_and_capped(content, state):
    adj, warnings, _ = check(content, state, adjudication(
        ruling(category="airstrikes", modifiers=["dense_urban", "night", "precision"]),
        ruling(order_id="t01-pa-1", modifiers=["dense_urban"])))
    assert adj.rulings[0].modifiers == ["dense_urban", "precision"] and adj.rulings[1].modifiers == []
    assert len(warnings) == 2


def test_breaks_agreement_must_name_an_active_agreement(content, state):
    state.agreements = [Agreement(id="a01-1", parties=["israel", "pa"], terms="Coordination", kinds=["security"],
                                  arenas=["west_bank"], formed_turn=1, start_turn=2, origin="player")]
    adj, warnings, _ = check(content, state, adjudication(ruling(breaks_agreement="a01-1"),
                                                          ruling(order_id="t01-pa-1", breaks_agreement="a09-9")))
    assert [r.breaks_agreement for r in adj.rulings] == ["a01-1", None] and len(warnings) == 1


def test_outside_moves_trimmed_to_four(content, state):  # Review Focus 4
    moves = [move(), move("hezbollah"), move("atlantis"), move(), move("hezbollah"), move(category="airstrikes", p_success=1.0)]
    adj, warnings, _ = check(content, state, adjudication(outside_moves=moves))
    assert [m.actor for m in adj.outside_moves] == ["us", "hezbollah", "us", "hezbollah"]
    assert len(warnings) == 2


def test_outside_move_values_checked(content, state):
    adj, _, _ = check(content, state, adjudication(outside_moves=[move(category="airstrikes", p_success=1.0,
                                                                        modifiers=["night"])]))
    assert adj.outside_moves[0].p_success == 0.9 and adj.outside_moves[0].modifiers == []


def test_proposal_needs_allowed_posture(content, state):
    assert check(content, state, with_proposal("us"))[0].proposal is None
    state.postures["us"] = "pressure_for_deal"
    assert check(content, state, with_proposal("us"))[0].proposal is not None
    assert check(content, state, with_proposal("atlantis"))[0].proposal is None


def us_offer(offer_id, to):
    return PendingOffer(id=offer_id, sender="israel", to=to, terms="Supplies", kinds=["supply"], arenas=["regional"],
                        channel="direct", turn=1, origin="player")


def test_offer_answer_must_come_from_an_outside_recipient(content, state):  # review I1
    state.offers = [us_offer("o01-israel-1", ["hamas", "us"])]
    answers = [OfferAnswer(offer_id="o01-israel-1", actor=actor, decision="accept") for actor in ("hamas", "hezbollah", "us")]
    adj, warnings, _ = check(content, state, adjudication(offer_answers=answers), {"o01-israel-1"})
    assert [answer.actor for answer in adj.offer_answers] == ["us"] and len(warnings) == 2


def test_offer_answers_only_for_outside_offers(content, state):
    state.offers = [us_offer("o01-israel-1", ["us"]), us_offer("o01-hamas-1", ["us"])]
    answers = [OfferAnswer(offer_id="o01-israel-1", actor="us", decision="accept"),
               OfferAnswer(offer_id="o01-hamas-1", actor="us", decision="accept")]
    adj, warnings, _ = check(content, state, adjudication(offer_answers=answers), {"o01-israel-1"})
    assert [a.offer_id for a in adj.offer_answers] == ["o01-israel-1"] and len(warnings) == 1


def test_missing_ruling_reasked_then_unadjudicated(content, state):  # Review Focus 4
    only_israel = adjudication(ruling()).model_dump_json()
    send = scripted_send({"adjudication": [only_israel, only_israel]})
    result = Umpire(content, state.postures).adjudicate(LLMClient(send), state, ORDERS, [], [], 0.3)
    assert result.unadjudicated == ["t01-pa-1"] and result.reasked
    assert [r.order_id for r in result.adjudication.rulings] == ["t01-israel-1"]
    assert "t01-pa-1" in result.user_message


def test_missing_ruling_filled_by_reask(content, state):
    first = adjudication(ruling(), outside_moves=[move()]).model_dump_json()
    second = adjudication(ruling(p_success=0.9), ruling(order_id="t01-pa-1")).model_dump_json()
    result = Umpire(content, state.postures).adjudicate(LLMClient(scripted_send({"adjudication": [first, second]})),
                                                        state, ORDERS, [], [], 0.3)
    assert result.unadjudicated == [] and result.reasked
    assert [(r.order_id, r.p_success) for r in result.adjudication.rulings] == [("t01-israel-1", 0.5), ("t01-pa-1", 0.5)]
    assert len(result.adjudication.outside_moves) == 1


def test_failed_adjudication_leaves_every_order_unadjudicated(content, state):
    result = Umpire(content, state.postures).adjudicate(LLMClient(scripted_send({"adjudication": ["{bad"] * 3})),
                                                        state, ORDERS, [], [], 0.3)
    assert result.unadjudicated == IDS and result.adjudication.rulings == [] and not result.reasked


def test_narrate_limits_words(content, state):
    long_view = json.dumps({"israel_view": "w " * 300, "hamas_view": "ok", "pa_view": "ok", "chronicle": "Quiet."})
    call, warnings = Umpire(content, state.postures).narrate(LLMClient(scripted_send({"narration": [long_view]})),
                                                            "What happened", 0.3)
    assert len(call.parsed.israel_view.split()) == 250 and len(warnings) == 1


def test_umpire_answer_naming_several_outside_recipients(content, state):  # smoke test finding
    state.offers = [us_offer("o01-israel-1", ["us", "hezbollah"])]
    answers = [OfferAnswer(offer_id="o01-israel-1", actor="us, hezbollah via us", decision="accept")]
    adj, warnings, _ = check(content, state, adjudication(offer_answers=answers), {"o01-israel-1"})
    assert [(answer.actor, answer.decision) for answer in adj.offer_answers] == [("us", "accept"), ("hezbollah", "accept")]
    assert warnings == []
