import re

from pydantic import BaseModel

from sim.content import Content, actor_aliases, canonical_actor
from sim.llm import CallResult, LLMClient
from sim.prompts import DIPLOMACY_CATEGORIES, adjudication_message, reply_json, umpire_system_prompt
from sim.schemas import PLAYERS, Adjudication, Narration, PlayerReply, limit_narration, limit_player_reply
from sim.state import GameState, PendingOffer

NO_DECISION = "(No decision was taken this period.)"
MAX_OUTSIDE_MOVES = 4
MAX_MODIFIERS = 2
MISSING_RULINGS = "You did not rule on: {ids}. Reply again with rulings for every order."


class AdjudicationResult(BaseModel):
    call: CallResult
    adjudication: Adjudication
    warnings: list[str]
    unadjudicated: list[str]
    user_message: str
    reasked: bool


def checked_values(content: Content, label: str, category: str, p_success: float, modifiers: list[str],
                   warnings: list[str]) -> dict:
    if category not in content.rules.categories or category in DIPLOMACY_CATEGORIES:
        warnings.append(f"{label}: unknown category {category}, filed as other")
        category = "other"
    rules_category = content.rules.categories[category]
    low, high = rules_category.base_success
    clamped = min(high, max(low, p_success))
    if clamped != p_success:
        warnings.append(f"{label}: success chance {p_success:g} clamped to {clamped:g}")
    allowed = [modifier for modifier in modifiers if modifier in rules_category.modifiers]
    if allowed != modifiers or len(allowed) > MAX_MODIFIERS:
        warnings.append(f"{label}: modifiers {modifiers} reduced to {allowed[:MAX_MODIFIERS]}")
    return {"category": category, "p_success": clamped, "modifiers": allowed[:MAX_MODIFIERS]}


def check_adjudication(adj: Adjudication, order_ids: list[str], content: Content, state: GameState,
                       outside_offer_ids: set[str]) -> tuple[Adjudication, list[str], list[str]]:
    warnings, rulings, seen = [], [], set()
    aliases = actor_aliases(content)
    known_targets = set(PLAYERS) | set(content.outside) | {"none"}
    active_agreements = {agreement.id for agreement in state.agreements if agreement.status == "active"}
    for ruling in adj.rulings:
        if ruling.order_id not in order_ids or ruling.order_id in seen:
            warnings.append(f"ruling for {'duplicate' if ruling.order_id in seen else 'unknown'} order {ruling.order_id} dropped")
            continue
        seen.add(ruling.order_id)
        update = checked_values(content, ruling.order_id, ruling.category, ruling.p_success, ruling.modifiers, warnings)
        if ruling.breaks_agreement and ruling.breaks_agreement not in active_agreements:
            warnings.append(f"{ruling.order_id}: no active agreement {ruling.breaks_agreement}")
            update["breaks_agreement"] = None
        if ruling.target is not None:
            target = canonical_actor(ruling.target, aliases)
            if target not in known_targets:
                warnings.append(f"{ruling.order_id}: unknown target {ruling.target}")
            update["target"] = target if target in known_targets else None
        rulings.append(ruling.model_copy(update=update))

    moves = [move for move in adj.outside_moves if move.actor in content.outside]
    warnings += [f"move by unknown outside actor {move.actor} dropped" for move in adj.outside_moves
                 if move.actor not in content.outside]
    if len(moves) > MAX_OUTSIDE_MOVES:
        warnings.append(f"{len(moves)} outside moves, kept the first {MAX_OUTSIDE_MOVES}")
        moves = moves[:MAX_OUTSIDE_MOVES]
    moves = [move.model_copy(update=checked_values(content, f"move by {move.actor}", move.category, move.p_success,
                                                   move.modifiers, warnings)
                             | {"target": canonical_actor(move.target, aliases)}) for move in moves]

    offers = {offer.id: offer for offer in state.offers if offer.id in outside_offer_ids}
    answers = []
    for answer in adj.offer_answers:
        recipients = offers[answer.offer_id].to if answer.offer_id in offers else []
        named = [name for name in recipients if name in content.outside
                 and (canonical_actor(answer.actor, aliases) == name
                      or re.search(rf"\b{re.escape(name)}\b", answer.actor.lower()))]
        if not named:
            warnings.append(f"answer by {answer.actor} to offer {answer.offer_id} dropped: not an outside actor it was sent to")
        answers += [answer.model_copy(update={"actor": name}) for name in named]

    proposal = adj.proposal
    if proposal:
        actor = content.outside.get(proposal.actor)
        recipients = [name for name in proposal.to if name in PLAYERS]
        if actor is None or state.postures.get(proposal.actor) not in actor.can_propose or not recipients:
            warnings.append(f"proposal by {proposal.actor} dropped: its posture does not allow one")
            proposal = None
        else:
            proposal = proposal.model_copy(update={"to": recipients})

    missing = [order_id for order_id in order_ids if order_id not in seen]
    return Adjudication(rulings=rulings, outside_moves=moves, offer_answers=answers, proposal=proposal), warnings, missing


class Umpire:
    def __init__(self, content: Content, postures: dict[str, str]):
        self.content = content
        self.system_prompt = umpire_system_prompt(content, postures)

    def adjudicate(self, client: LLMClient, state: GameState, orders: list[dict], offers_to_outside: list[PendingOffer],
                   recent_chronicle: list[str], temperature: float) -> AdjudicationResult:
        message = adjudication_message(state, orders, offers_to_outside, recent_chronicle)
        messages = [{"role": "system", "content": self.system_prompt}, {"role": "user", "content": message}]
        order_ids = [order["id"] for order in orders]
        outside_offer_ids = {offer.id for offer in offers_to_outside}
        call = client.complete(messages, Adjudication, temperature, "adjudication")
        if call.parsed is None:
            return AdjudicationResult(call=call, adjudication=Adjudication(rulings=[]),
                                      warnings=[f"adjudication failed: {call.error}"], unadjudicated=order_ids,
                                      user_message=message, reasked=False)
        adjudication, warnings, missing = check_adjudication(call.parsed, order_ids, self.content, state,
                                                             outside_offer_ids)
        reasked = bool(missing)
        if missing:
            retry = messages + [{"role": "assistant", "content": call.raw},
                                {"role": "user", "content": MISSING_RULINGS.format(ids=", ".join(missing))}]
            call = client.complete(retry, Adjudication, temperature, "adjudication")
            if call.parsed:
                extra = Adjudication(rulings=[ruling for ruling in call.parsed.rulings if ruling.order_id in missing])
                checked, extra_warnings, missing = check_adjudication(extra, missing, self.content, state, set())
                adjudication.rulings += checked.rulings
                warnings += extra_warnings
        warnings += [f"no ruling for {order_id}; it has no effect" for order_id in missing]
        return AdjudicationResult(call=call, adjudication=adjudication, warnings=warnings, unadjudicated=missing,
                                  user_message=message, reasked=reasked)

    def narrate(self, client: LLMClient, message: str, temperature: float) -> tuple[CallResult, list[str]]:
        messages = [{"role": "system", "content": self.system_prompt}, {"role": "user", "content": message}]
        call = client.complete(messages, Narration, temperature, "narration")
        return call, limit_narration(call.parsed) if call.parsed else []


class PlayerAgent:
    def __init__(self, actor: str, system_prompt: str, context_budget_tokens: int, keep_turns: int = 4):
        self.actor = actor
        self.system_prompt = system_prompt
        self.context_budget_tokens = context_budget_tokens
        self.keep_turns = keep_turns
        self.transcript = [{"role": "system", "content": system_prompt}]
        self.views: list[tuple[str, str]] = []
        self.last_prompt_tokens = 0

    def act(self, client: LLMClient, report: str, temperature: float) -> tuple[CallResult, list[str]]:
        self.transcript.append({"role": "user", "content": report})
        result = client.complete(self.transcript, PlayerReply, temperature, self.actor)
        warnings = limit_player_reply(result.parsed) if result.parsed else []
        self.transcript.append({"role": "assistant", "content": reply_json(result.parsed) if result.parsed else NO_DECISION})
        self.last_prompt_tokens = result.prompt_tokens // max(1, result.attempts)
        if result.error and result.error.startswith("request rejected"):
            self.last_prompt_tokens = self.context_budget_tokens + 1
        return result, warnings

    def remember_view(self, date: str, view: str) -> None:
        self.views.append((date, view))

    def switch_profile(self, system_prompt: str) -> None:
        self.system_prompt = system_prompt

    def compress_if_needed(self) -> bool:
        if self.last_prompt_tokens <= self.context_budget_tokens:
            return False
        kept = self.transcript[1:][-2 * self.keep_turns:]
        summarized_views = self.views[:max(0, len(self.views) - len(kept) // 2 - 1)]
        summary = "\n".join(f"{date}: {view}" for date, view in summarized_views)
        system = self.system_prompt + (f"\n\nWhat you learned in earlier periods:\n{summary}" if summary else "")
        self.transcript = [{"role": "system", "content": system}] + kept
        self.last_prompt_tokens = 0
        return True

    def to_dict(self) -> dict:
        return {"actor": self.actor, "system_prompt": self.system_prompt,
                "context_budget_tokens": self.context_budget_tokens, "keep_turns": self.keep_turns,
                "transcript": self.transcript, "views": [list(view) for view in self.views],
                "last_prompt_tokens": self.last_prompt_tokens}

    @classmethod
    def from_dict(cls, data: dict) -> "PlayerAgent":
        agent = cls(data["actor"], data["system_prompt"], data["context_budget_tokens"], data["keep_turns"])
        agent.transcript = data["transcript"]
        agent.views = [tuple(view) for view in data["views"]]
        agent.last_prompt_tokens = data["last_prompt_tokens"]
        return agent
