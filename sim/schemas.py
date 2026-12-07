from typing import Literal

from pydantic import BaseModel, Field

PLAYERS = ["israel", "hamas", "pa"]
ARENAS = ["gaza", "west_bank", "intra_palestinian", "regional"]

Arena = Literal["gaza", "west_bank", "intra_palestinian", "regional"]
Scale = Literal["small", "medium", "large"]
Decision = Literal["accept", "reject", "counter"]
AgreementKind = Literal["ceasefire", "exchange", "aid", "revenue", "supply", "security", "governance", "political"]

MAX_ORDERS = 3
PLAYER_WORD_LIMITS = {"assessment": 150, "public_statement": 80}
NARRATION_WORD_LIMITS = {"israel_view": 250, "hamas_view": 250, "pa_view": 250, "chronicle": 150}


class Commit(BaseModel):
    manpower: int = 0
    money_musd: float = 0
    munitions: dict[str, int] = {}


class Order(BaseModel):
    action: str
    target: str
    commit: Commit
    covert: bool = False


class Transfer(BaseModel):
    giver: str
    receiver: str
    item: str
    amount: float


class Offer(BaseModel):
    to: list[str]
    terms: str
    kinds: list[AgreementKind]
    arenas: list[Arena] = Field(min_length=1)
    transfers: list[Transfer] = []
    guarantors: list[str] = []
    channel: str


class Response(BaseModel):
    offer_id: str
    decision: Decision
    counter_terms: str | None = None


class PlayerReply(BaseModel):
    assessment: str
    orders: list[Order] = Field(min_length=1)
    offers: list[Offer] = []
    responses: list[Response] = []
    public_statement: str


class Ruling(BaseModel):
    order_id: str
    category: str
    scale: Scale
    p_success: float
    modifiers: list[str] = []
    arena: Arena
    breaks_agreement: str | None = None
    target: str | None = None
    reason: str


class OutsideMove(BaseModel):
    actor: str
    action: str
    target: str
    category: str
    scale: Scale
    p_success: float
    modifiers: list[str] = []
    arena: Arena
    covert: bool = False
    reason: str


class OfferAnswer(BaseModel):
    offer_id: str
    actor: str
    decision: Decision
    counter_terms: str | None = None


class OutsideProposal(BaseModel):
    actor: str
    to: list[str]
    terms: str
    kinds: list[AgreementKind]
    arenas: list[Arena] = Field(min_length=1)
    transfers: list[Transfer] = []


class Adjudication(BaseModel):
    rulings: list[Ruling]
    outside_moves: list[OutsideMove] = []
    offer_answers: list[OfferAnswer] = []
    proposal: OutsideProposal | None = None


class Narration(BaseModel):
    israel_view: str
    hamas_view: str
    pa_view: str
    chronicle: str


class ForcedOrder(BaseModel):
    turn: int
    actor: str
    action: str
    target: str = "none"
    covert: bool = False


class ForcedEvent(BaseModel):
    turn: int
    event: str


def cut_words(model: BaseModel, field: str, limit: int) -> str | None:
    words = getattr(model, field).split()
    if len(words) <= limit:
        return None
    setattr(model, field, " ".join(words[:limit]))
    return f"{field}: {len(words)} words, cut to {limit}"


def limit_player_reply(reply: PlayerReply) -> list[str]:
    warnings = []
    if len(reply.orders) > MAX_ORDERS:
        warnings.append(f"orders: {len(reply.orders)} given, kept the first {MAX_ORDERS}")
        reply.orders = reply.orders[:MAX_ORDERS]
    for field, limit in PLAYER_WORD_LIMITS.items():
        if warning := cut_words(reply, field, limit):
            warnings.append(warning)
    return warnings


def limit_narration(narration: Narration) -> list[str]:
    return [warning for field, limit in NARRATION_WORD_LIMITS.items() if (warning := cut_words(narration, field, limit))]
