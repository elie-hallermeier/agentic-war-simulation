"""Assemble config/start_state.yaml and config/rules.yaml from the researched parts in config/parts/."""
from datetime import date
from pathlib import Path

import yaml

CONFIG = Path(__file__).parents[1] / "config"
AS_OF = date(2026, 12, 5)
START_DATE = date(2026, 12, 7)


def load_part(name: str) -> dict:
    return yaml.safe_load((CONFIG / "parts" / name).read_text())


def main() -> None:
    players = load_part("start_state_players.yaml")
    outside = load_part("start_state_outside.yaml")
    start_state = {"as_of": AS_OF, "start_date": START_DATE, "books": players["books"] | outside["books"],
                   "shared": players["shared"], "trust": players["trust"]}
    rules = load_part("rules_main.yaml") | load_part("succession.yaml")
    (CONFIG / "start_state.yaml").write_text(yaml.safe_dump(start_state, sort_keys=False, allow_unicode=True, width=120))
    (CONFIG / "rules.yaml").write_text(yaml.safe_dump(rules, sort_keys=False, allow_unicode=True, width=120))
    print("Wrote config/start_state.yaml and config/rules.yaml")


if __name__ == "__main__":
    main()
