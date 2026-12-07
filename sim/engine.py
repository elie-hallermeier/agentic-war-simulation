from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
from random import Random

from pydantic import BaseModel

from sim.agents import PlayerAgent, Umpire
from sim.content import Content, actor_aliases, canonical_actor
from sim.diplomacy import (add_outside_proposal, apply_agreement_effects, apply_offer_answers, apply_responses,
                           apply_violations, expire_offers, register_offers)
from sim.leadership import LeadershipChange, check_leadership
from sim.llm import CallResult, LLMClient
from sim.prompts import (leadership_note, long_date, narration_message, player_system_prompt, turn_report,
                         visible_actions)
from sim.regime import game_outcome, summarize_turn
from sim.resolve import (PlannedAction, apply_upkeep, arena_metrics, detect_covert, resolve_actions,
                         roll_random_events)
from sim.runlog import RunLog
from sim.schemas import PLAYERS, ForcedEvent, ForcedOrder, PlayerReply
from sim.state import GameState, PendingOffer, check_books, initial_state

NO_REPORT = "No reliable reports reached you in these two weeks."
LOCAL_POPULATIONS = {"israeli", "palestinian", "international"}
TWO_WEEKS = timedelta(days=14)


class GameConfig(BaseModel):
    experiment: str
    arm: str = "main"
    game_id: str
    seed: int
    turns: int = 26
    model: str
    base_url: str
    extra_body: dict = {}
    temperature_players: float = 0.8
    temperature_umpire: float = 0.3
    context_budget_tokens: int = 48000
    profiles: dict[str, str]
    postures: dict[str, str] = {}
    forced_orders: list[ForcedOrder] = []
    forced_events: list[ForcedEvent] = []
    branch_from: str | None = None
    branch_turn: int | None = None


def call_record(call: CallResult) -> dict:
    return {"parsed": call.parsed.model_dump(mode="json") if call.parsed else None, "raw": call.raw,
            "attempts": call.attempts, "error": call.error, "truncated": call.truncated,
            "prompt_tokens": call.prompt_tokens,
            "completion_tokens": call.completion_tokens, "seconds": round(call.seconds, 2)}


def diplomacy_action(turn: int, actor: str, number: int, category: str, text: str, target: str, arena: str,
                     known_to: list[str]) -> PlannedAction:
    return PlannedAction(id=f"t{turn:02d}-{actor}-d{number}", actor=actor, action=text, target=target, covert=True,
                         category=category, scale="small", p_success=1.0, arena=arena,
                         known_to=[name for name in known_to if name in PLAYERS and name != actor])


class Game:
    def __init__(self, cfg: GameConfig, content: Content, client: LLMClient, log: RunLog):
        self.cfg = cfg
        self.content = content
        self.rules = content.rules
        self.client = client
        self.log = log
        self.known_actors = set(PLAYERS) | set(content.outside)
        self.aliases = actor_aliases(content)
        self.statements: dict[str, str] = {}
        self.chronicle: list[str] = []
        self.notes: dict[str, str] = {}

    def start_or_resume(self) -> None:
        self.log.discard_unfinished_turns()
        new_branch = bool(self.cfg.branch_from) and not self.log.last_complete_turn()
        if new_branch:
            self.log.copy_turns_from(RunLog(Path(self.cfg.branch_from)), self.cfg.branch_turn)
        last_turn = self.log.last_complete_turn()
        if last_turn:
            self.restore(last_turn)
            if new_branch:
                self.state.postures |= self.cfg.postures
        else:
            self.state = initial_state(self.content, self.cfg.profiles, self.cfg.postures)
            self.agents = {player: PlayerAgent(player, self.system_prompt(player), self.cfg.context_budget_tokens)
                           for player in PLAYERS}
        self.umpire = Umpire(self.content, self.state.postures)
        if not (self.log.game_dir / "config.json").exists():
            self.log.write_config(self.cfg.model_dump(mode="json") | {
                "umpire_system_prompt": self.umpire.system_prompt,
                "player_system_prompts": {player: agent.system_prompt for player, agent in self.agents.items()},
                "content_as_of": self.content.start.as_of.isoformat()})

    def system_prompt(self, player: str) -> str:
        return player_system_prompt(self.content, player, self.state.books[player].profile, self.state.postures)

    def restore(self, turn: int) -> None:
        self.state, agents = self.log.load_turn(turn)
        self.agents = {player: PlayerAgent.from_dict(agents[player]) for player in PLAYERS}
        records = self.log.read_turns()
        self.chronicle = [(record["narration"]["parsed"] or {}).get("chronicle", "") for record in records]
        last = records[-1]
        self.statements = {player: data["reply"]["public_statement"] for player, data in last["players"].items()
                           if data["reply"]}
        self.notes = {change["actor"]: leadership_note(self.content, LeadershipChange(**change))
                      for change in last["leadership_changes"]}

    def play_turn(self, turn: int) -> None:
        state = self.state
        state.turn = turn
        state.date = self.content.start.start_date + TWO_WEEKS * (turn - 1)
        rng = Random(f"{self.cfg.seed}:{turn}")
        forced = {order.actor: order for order in self.cfg.forced_orders if order.turn == turn}
        warnings: list[str] = []

        reports = {}
        for player, agent in self.agents.items():
            agent.compress_if_needed()
            reports[player] = turn_report(state, player, agent.views[-1][1] if agent.views else None, self.statements,
                                          [offer for offer in state.offers if player in offer.to],
                                          self.content.calendar, self.notes.pop(player, None), forced.get(player))
        with ThreadPoolExecutor(max_workers=len(PLAYERS)) as pool:
            futures = {player: pool.submit(self.agents[player].act, self.client, reports[player],
                                           self.cfg.temperature_players) for player in PLAYERS}
            results = {player: future.result() for player, future in futures.items()}
        replies: dict[str, PlayerReply | None] = {player: results[player][0].parsed for player in PLAYERS}
        for player in PLAYERS:
            warnings += [f"{player}: {warning}" for warning in results[player][1]]

        orders = self.collect_orders(turn, replies, forced)
        diplomacy, offers_made, formed, diplomacy_warnings = self.handle_player_diplomacy(turn, replies)
        warnings += diplomacy_warnings

        offers_to_outside = [offer for offer in state.offers if any(name in self.content.outside for name in offer.to)]
        adjudication = self.umpire.adjudicate(self.client, state, orders, offers_to_outside, self.chronicle[-3:],
                                              self.cfg.temperature_umpire)
        planned, planning_warnings = self.planned_actions(turn, orders, adjudication.adjudication)
        planned += diplomacy
        warnings += planning_warnings

        resolved, casualties, resolve_warnings = resolve_actions(state, self.rules, planned, rng)
        warnings += resolve_warnings
        detect_covert(resolved, self.rules, rng)
        outside_formed, outside_counters, answer_warnings = apply_offer_answers(
            state, adjudication.adjudication.offer_answers, turn, self.rules)
        formed += outside_formed
        offers_made += outside_counters
        warnings += answer_warnings
        proposal = adjudication.adjudication.proposal
        proposal_offer = None
        if proposal:
            proposal_offer, proposal_warnings = add_outside_proposal(state, proposal, turn, self.rules)
            warnings += proposal_warnings
        violated = apply_violations(state, resolved, self.rules, turn)
        warnings += apply_agreement_effects(state, self.rules, turn)
        event_ids, event_casualties = roll_random_events(
            state, self.rules, rng, [event.event for event in self.cfg.forced_events if event.turn == turn])
        casualties += event_casualties
        elections = [entry.actor for entry in self.content.calendar
                     if entry.type == "election" and state.date <= entry.date < state.date + TWO_WEEKS]
        changes = check_leadership(state, self.rules, resolved, event_ids, elections, rng)
        warnings += apply_upkeep(state, self.rules)
        expired = expire_offers(state, turn, self.rules)
        summary = summarize_turn(state, self.rules, arena_metrics(resolved, casualties))
        warnings += [f"books: {problem}" for problem in check_books(state)]

        diplomacy_lines = {
            "agreements formed": [f"{agreement.id} between {', '.join(agreement.parties)}: {agreement.terms}"
                                  for agreement in formed],
            "agreements violated": violated,
            "outside proposal": [f"{proposal_offer.id} from {proposal_offer.sender} to {', '.join(proposal_offer.to)}: "
                                 f"{proposal_offer.terms}"] if proposal_offer else [],
        }
        events = [event.description for event in self.rules.random_events if event.id in event_ids]
        message = narration_message(state, resolved, casualties, events, changes, visible_actions(resolved),
                                    diplomacy_lines)
        narration_call, narration_warnings = self.umpire.narrate(self.client, message, self.cfg.temperature_umpire)
        narration = narration_call.parsed
        for player in PLAYERS:
            self.agents[player].remember_view(long_date(state.date),
                                              getattr(narration, f"{player}_view") if narration else NO_REPORT)
        self.chronicle.append(narration.chronicle if narration else "")
        for change in changes:
            self.agents[change.actor].switch_profile(self.system_prompt(change.actor))
            self.notes[change.actor] = leadership_note(self.content, change)
        self.statements = {player: reply.public_statement for player, reply in replies.items() if reply}

        record = {
            "turn": turn,
            "date": state.date.isoformat(),
            "players": {player: {"report": reports[player], "reply": call_record(results[player][0])["parsed"],
                                 **{key: value for key, value in call_record(results[player][0]).items() if key != "parsed"},
                                 "warnings": results[player][1]} for player in PLAYERS},
            "orders": orders,
            "adjudication": call_record(adjudication.call) | {
                "user_message": adjudication.user_message, "parsed": adjudication.adjudication.model_dump(mode="json"),
                "warnings": adjudication.warnings, "unadjudicated": adjudication.unadjudicated,
                "reasked": adjudication.reasked},
            "resolved": [action.model_dump(mode="json") for action in resolved],
            "casualties": [event.model_dump(mode="json") for event in casualties],
            "diplomacy": {"offers": [offer.model_dump(mode="json") for offer in offers_made],
                          "agreements_formed": [agreement.model_dump(mode="json") for agreement in formed],
                          "violated": violated,
                          "proposal": proposal_offer.model_dump(mode="json") if proposal_offer else None},
            "random_events": event_ids,
            "leadership_changes": [change.model_dump(mode="json") for change in changes],
            "summary": summary.model_dump(mode="json"),
            "narration": call_record(narration_call) | {"user_message": message, "warnings": narration_warnings},
            "warnings": warnings,
        }
        self.log.save_turn(turn, record, state, {player: agent.to_dict() for player, agent in self.agents.items()})

    def collect_orders(self, turn: int, replies: dict[str, PlayerReply | None],
                       forced: dict[str, ForcedOrder]) -> list[dict]:
        orders = []
        for player in PLAYERS:
            own = replies[player].orders if replies[player] else []
            number = 1
            if player in forced:
                order = forced[player]
                orders.append({"id": f"t{turn:02d}-{player}-1", "actor": player, "action": order.action,
                               "target": canonical_actor(order.target, self.aliases), "commit": {},
                               "covert": order.covert, "forced": True})
                own, number = own[:2], 2
            for offset, order in enumerate(own):
                orders.append({"id": f"t{turn:02d}-{player}-{number + offset}", "actor": player, "action": order.action,
                               "target": canonical_actor(order.target, self.aliases),
                               "commit": order.commit.model_dump(), "covert": order.covert, "forced": False})
        return orders

    def handle_player_diplomacy(self, turn: int, replies: dict[str, PlayerReply | None]):
        state = self.state
        actions, offers_made, formed, warnings = [], [], [], []
        for player in PLAYERS:
            reply = replies[player]
            if reply is None:
                continue
            known: dict[str, PendingOffer] = {offer.id: offer for offer in state.offers}
            offers = [offer.model_copy(update={
                "to": [canonical_actor(name, self.aliases) for name in offer.to],
                "transfers": [transfer.model_copy(update={"giver": canonical_actor(transfer.giver, self.aliases),
                                                          "receiver": canonical_actor(transfer.receiver, self.aliases)})
                              for transfer in offer.transfers]}) for offer in reply.offers]
            responses = [response.model_copy(update={"offer_id": response.offer_id.strip().lower()})
                         for response in reply.responses]
            made, offer_warnings = register_offers(state, player, offers, turn, self.rules, self.known_actors)
            valid = [response for response in responses
                     if response.offer_id in known and player in known[response.offer_id].to]
            player_formed, counters, response_warnings = apply_responses(state, player, responses, turn, self.rules)
            offers_made += made + counters
            formed += player_formed
            warnings += offer_warnings + response_warnings
            entries = [("diplomacy_offer", f"Offer {offer.id}: {offer.terms}", offer.to[0], offer.arenas[0], offer.to)
                       for offer in made + counters]
            entries += [(f"diplomacy_{response.decision}", f"{response.decision.capitalize()}s offer {response.offer_id}",
                         known[response.offer_id].sender, known[response.offer_id].arenas[0],
                         [known[response.offer_id].sender, *known[response.offer_id].to])
                        for response in valid if response.decision != "counter"]
            actions += [diplomacy_action(turn, player, number, *entry) for number, entry in enumerate(entries, 1)]
        return actions, offers_made, formed, warnings

    def planned_actions(self, turn: int, orders: list[dict], adjudication) -> list[PlannedAction]:
        rulings = {ruling.order_id: ruling for ruling in adjudication.rulings}
        planned = [PlannedAction(id=order["id"], actor=order["actor"], action=order["action"],
                                 target=rulings[order["id"]].target or order["target"], covert=order["covert"],
                                 forced=order["forced"], **rulings[order["id"]].model_dump(exclude={"order_id", "reason",
                                                                                                    "target"}))
                   for order in orders if order["id"] in rulings]
        planned += [PlannedAction(id=f"t{turn:02d}-{move.actor}-x{number}", outside=True,
                                  **move.model_dump(exclude={"reason"}))
                    for number, move in enumerate(adjudication.outside_moves, 1)]
        warnings = []
        for action in planned:
            warnings += (self.apply_fixed_target(action) + self.refile_impossible(action)
                         + self.move_to_regional_arena(action))
        return planned, warnings

    def apply_fixed_target(self, action: PlannedAction) -> list[str]:
        fixed = self.rules.categories[action.category].fixed_target
        if fixed and action.actor == fixed:
            category = action.category
            self.file_as_other(action)
            return [f"{action.id}: {fixed} cannot order {category} on itself; filed as other"]
        if not fixed or action.target == fixed:
            return []
        old_target, action.target = action.target, fixed
        return [f"{action.id}: {action.category} goes to {fixed}; target {old_target} changed"]

    def refile_impossible(self, action: PlannedAction) -> list[str]:
        missing = [name for name in self.rules.categories[action.category].cost.munitions
                   if action.actor in self.state.books and name not in self.state.books[action.actor].munitions]
        if not missing:
            return []
        self.file_as_other(action)
        return [f"{action.id}: {action.actor} has no {', '.join(missing)}; filed as other"]

    def file_as_other(self, action: PlannedAction) -> None:
        low, high = self.rules.categories["other"].base_success
        action.category, action.modifiers = "other", []
        action.p_success = min(high, max(low, action.p_success))

    def move_to_regional_arena(self, action: PlannedAction) -> list[str]:
        populations = {self.rules.populations.get(action.actor), self.rules.populations.get(action.target)} - {None}
        if action.arena == "regional" or populations <= LOCAL_POPULATIONS:
            return []
        old_arena, action.arena = action.arena, "regional"
        return [f"{action.id}: arena {old_arena} changed to regional ({action.actor} → {action.target})"]


def run_game(cfg: GameConfig, content: Content, client: LLMClient, game_dir: Path) -> dict:
    log = RunLog(game_dir)
    game = Game(cfg, content, client, log)
    game.start_or_resume()
    for turn in range(game.state.turn + 1, cfg.turns + 1):
        game.play_turn(turn)
    outcome = game_outcome(game.state, content.rules)
    log.finish(outcome)
    return outcome
