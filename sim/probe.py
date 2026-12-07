import json
from collections import Counter
from pathlib import Path
from statistics import mean, pstdev

from sim.agents import check_adjudication
from sim.content import Content
from sim.llm import LLMClient
from sim.runlog import RunLog, write_atomic
from sim.schemas import Adjudication


def mode_share(values: list[str]) -> float:
    return Counter(values).most_common(1)[0][1] / len(values)


def probe_umpire(game_dir: Path, turn: int, repeats: int, client: LLMClient, content: Content) -> dict:
    log = RunLog(game_dir)
    config = log.read_config()
    record = log.read_turns()[turn - 1]
    state, _ = log.load_turn(turn)
    messages = [{"role": "system", "content": config["umpire_system_prompt"]},
                {"role": "user", "content": record["adjudication"]["user_message"]}]
    order_ids = [order["id"] for order in record["orders"]]
    samples = []
    for _ in range(repeats):
        call = client.complete(messages, Adjudication, config["temperature_umpire"], "adjudication")
        if call.parsed:
            samples.append(check_adjudication(call.parsed, order_ids, content, state, set())[0])
    orders = {}
    for order_id in order_ids:
        rulings = [ruling for sample in samples for ruling in sample.rulings if ruling.order_id == order_id]
        if rulings:
            chances = [ruling.p_success for ruling in rulings]
            orders[order_id] = {"rulings": len(rulings),
                                "category_mode_share": mode_share([ruling.category for ruling in rulings]),
                                "scale_mode_share": mode_share([ruling.scale for ruling in rulings]),
                                "p_mean": mean(chances), "p_std": pstdev(chances)}
    result = {"turn": turn, "repeats": repeats, "valid_replies": len(samples), "orders": orders}
    write_atomic(game_dir / f"probe_turn_{turn:02d}.json", json.dumps(result, indent=2).encode())
    return result
