import gzip
import json
import os
from pathlib import Path

from sim.state import GameState


def write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(data)
    os.replace(temporary, path)


class RunLog:
    def __init__(self, game_dir: Path):
        self.game_dir = game_dir
        self.turns_path = game_dir / "turns.jsonl"

    def snapshot_path(self, kind: str, turn: int) -> Path:
        return self.game_dir / kind / f"turn_{turn:02d}.json.gz"

    def write_config(self, data: dict) -> None:
        write_atomic(self.game_dir / "config.json", json.dumps(data, indent=2, default=str).encode())

    def read_config(self) -> dict:
        return json.loads((self.game_dir / "config.json").read_text())

    def save_turn(self, turn: int, record: dict, state: GameState, agents: dict[str, dict]) -> None:
        write_atomic(self.snapshot_path("state", turn), gzip.compress(state.model_dump_json().encode()))
        write_atomic(self.snapshot_path("agents", turn), gzip.compress(json.dumps(agents).encode()))
        with self.turns_path.open("a") as file:
            file.write(json.dumps(record, default=str) + "\n")
            file.flush()
            os.fsync(file.fileno())

    def read_turns(self) -> list[dict]:
        if not self.turns_path.exists():
            return []
        records = []
        for line in self.turns_path.read_text().splitlines():
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                break
            if record.get("turn") != len(records) + 1 or not self.snapshot_path("state", record["turn"]).exists():
                break
            records.append(record)
        return records

    def last_complete_turn(self) -> int:
        return len(self.read_turns())

    def discard_unfinished_turns(self) -> None:
        records = self.read_turns()
        if self.turns_path.exists():
            write_atomic(self.turns_path, "".join(json.dumps(record, default=str) + "\n" for record in records).encode())

    def copy_turns_from(self, source: "RunLog", turn: int) -> None:
        records = source.read_turns()[:turn]
        for record in records:
            for kind in ("state", "agents"):
                write_atomic(self.snapshot_path(kind, record["turn"]),
                             source.snapshot_path(kind, record["turn"]).read_bytes())
        write_atomic(self.turns_path, "".join(json.dumps(record, default=str) + "\n" for record in records).encode())

    def load_turn(self, turn: int) -> tuple[GameState, dict[str, dict]]:
        state = GameState.model_validate_json(gzip.decompress(self.snapshot_path("state", turn).read_bytes()))
        agents = json.loads(gzip.decompress(self.snapshot_path("agents", turn).read_bytes()))
        return state, agents

    def finish(self, outcome: dict) -> None:
        write_atomic(self.game_dir / "outcome.json", json.dumps(outcome, indent=2).encode())
        entries = [f"## {record['date']}\n\n{(record['narration'].get('parsed') or {}).get('chronicle', '')}\n"
                   for record in self.read_turns()]
        write_atomic(self.game_dir / "chronicle.md", "\n".join(entries).encode())
        (self.game_dir / "DONE").write_text("")

    def is_done(self) -> bool:
        return (self.game_dir / "DONE").exists()
