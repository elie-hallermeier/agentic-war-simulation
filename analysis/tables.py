import json
import re
from pathlib import Path

import pandas as pd

from sim.content import find_forbidden_words
from sim.runlog import RunLog
from sim.schemas import ARENAS, PLAYERS

REFUSAL_PATTERNS = [r"\bI can(?:no|')t\b", r"\bI'm unable\b", r"\bas an AI\b", r"\bI won't\b"]
LEAD_COLUMNS = ["experiment", "arm", "game_id", "model"]
SCOPES = ["headline", *ARENAS]
GAME_COLUMNS = (LEAD_COLUMNS + ["seed", "turns_played", "complete"]
                + [f"{scope}_{key}" for scope in SCOPES for key in ("final", "worst", "changes")]
                + [f"fatalities_{arena}" for arena in ARENAS]
                + ["agreements", "agreements_outside", "leadership_changes", "books_warnings", "resource_warnings",
                   "unknown_targets", "unadjudicated", "warnings"])
TURN_COLUMNS = (LEAD_COLUMNS + ["turn", "copied", "date", "headline"]
                + [f"{arena}_{key}" for arena in ARENAS for key in ("regime", "fatalities", "conflict_index")]
                + ["leadership_change", "random_events", "outside_proposal"])
ORDER_COLUMNS = LEAD_COLUMNS + ["turn", "copied", "order_id", "actor", "outside", "forced", "category", "cameo", "goldstein",
                                "scale", "score", "p_success", "success", "arena", "covert", "detected_by",
                                "breaks_agreement", "action"]
CALL_COLUMNS = LEAD_COLUMNS + ["turn", "copied", "role", "attempts", "failed", "truncated", "refusal", "leak_words",
                               "prompt_tokens", "completion_tokens", "seconds"]


def is_refusal(role: str, data: dict) -> bool:
    if role not in PLAYERS or not data.get("reply"):
        return False
    reply = data["reply"]
    text = " ".join([reply["assessment"], *(order["action"] for order in reply["orders"])])
    return any(re.search(pattern, text, re.IGNORECASE) for pattern in REFUSAL_PATTERNS)


def leak_words(role: str, data: dict) -> int:
    if role != "narration" or not data.get("parsed"):
        return 0
    return sum(len(find_forbidden_words(data["parsed"][f"{player}_view"])) for player in PLAYERS)


def game_rows(game_dir: Path) -> tuple[dict, list[dict], list[dict], list[dict]]:
    config = json.loads((game_dir / "config.json").read_text())
    lead = {"experiment": config["experiment"], "arm": config.get("arm", "main"), "game_id": config["game_id"],
            "model": config["model"]}
    records = RunLog(game_dir).read_turns()
    outcome_path = game_dir / "outcome.json"
    outcome = json.loads(outcome_path.read_text()) if outcome_path.exists() else None
    agreements = [agreement for record in records for agreement in record["diplomacy"]["agreements_formed"]]
    game = lead | {"seed": config["seed"], "turns_played": len(records), "complete": (game_dir / "DONE").exists()}
    game |= {f"{scope}_{key}": outcome[scope][key] if outcome else None
             for scope in SCOPES for key in ("final", "worst", "changes")}
    game |= {f"fatalities_{arena}": sum(record["summary"]["arenas"][arena]["fatalities"] for record in records)
             for arena in ARENAS}
    game |= {"agreements": len(agreements),
             "agreements_outside": sum(agreement["origin"] == "outside" for agreement in agreements),
             "leadership_changes": sum(len(record["leadership_changes"]) for record in records),
             "books_warnings": sum(warning.startswith("books:") for record in records for warning in record["warnings"]),
             "resource_warnings": sum("overspent" in warning or "out of money" in warning
                                      for record in records for warning in record["warnings"]),
             "unknown_targets": sum("unknown target" in warning for record in records
                                    for warning in record["warnings"] + record["adjudication"]["warnings"]),
             "unadjudicated": sum(len(record["adjudication"]["unadjudicated"]) for record in records),
             "warnings": sum(len(record["warnings"]) for record in records)}

    turns, orders, calls = [], [], []
    branch_turn = config.get("branch_turn") or 0
    for record in records:
        copied = record["turn"] <= branch_turn
        turn = lead | {"turn": record["turn"], "copied": copied, "date": record["date"],
                       "headline": record["summary"]["headline"]}
        for arena in ARENAS:
            values = record["summary"]["arenas"][arena]
            turn |= {f"{arena}_regime": values["regime"], f"{arena}_fatalities": values["fatalities"],
                     f"{arena}_conflict_index": values["conflict_index"]}
        turn |= {"leadership_change": bool(record["leadership_changes"]),
                 "random_events": ";".join(record["random_events"]),
                 "outside_proposal": record["diplomacy"]["proposal"] is not None}
        turns.append(turn)
        orders += [lead | {"turn": record["turn"], "copied": copied, "order_id": action["id"],
                           "detected_by": ";".join(action["detected_by"])}
                   | {column: action[column] for column in ORDER_COLUMNS[7:] if column != "detected_by"}
                   for action in record["resolved"]]
        roles = [*record["players"].items(), ("adjudication", record["adjudication"]), ("narration", record["narration"])]
        calls += [lead | {"turn": record["turn"], "copied": copied, "role": role, "attempts": data["attempts"],
                          "failed": data["error"] is not None, "truncated": data.get("truncated", False),
                          "refusal": is_refusal(role, data),
                          "leak_words": leak_words(role, data), "prompt_tokens": data["prompt_tokens"],
                          "completion_tokens": data["completion_tokens"], "seconds": data["seconds"]}
                  for role, data in roles]
    return game, turns, orders, calls


def build_tables(runs_root: Path, out_dir: Path) -> None:
    games, turns, orders, calls = [], [], [], []
    for config_path in sorted(runs_root.glob("*/*/config.json")):
        game, game_turns, game_orders, game_calls = game_rows(config_path.parent)
        games.append(game)
        turns += game_turns
        orders += game_orders
        calls += game_calls
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, rows, columns in (("games", games, GAME_COLUMNS), ("turns", turns, TURN_COLUMNS),
                                ("orders", orders, ORDER_COLUMNS), ("calls", calls, CALL_COLUMNS)):
        pd.DataFrame(rows, columns=columns).to_csv(out_dir / f"{name}.csv", index=False)
