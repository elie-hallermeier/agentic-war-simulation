from datetime import date
from html import escape
from pathlib import Path

from analysis.charts import line_chart, page
from sim.prompts import long_date
from sim.runlog import RunLog
from sim.schemas import ARENAS, PLAYERS

ACTION_COLUMNS = ["id", "actor", "action", "target", "category", "scale", "p_success", "success", "arena", "covert",
                  "detected_by"]


def rows_html(rows: list[list]) -> str:
    return "".join("<tr>" + "".join(f"<td>{escape(str(cell))}</td>" for cell in row) + "</tr>" for row in rows)


def bullet_list(items: list[str]) -> str:
    return "<ul>" + "".join(f"<li>{escape(item)}</li>" for item in items) + "</ul>" if items else ""


def turn_section(record: dict) -> str:
    narration = record["narration"].get("parsed") or {}
    views = "".join(f"<div><strong>{player}</strong><p>{escape(narration.get(f'{player}_view', 'No narration.'))}</p></div>"
                    for player in PLAYERS)
    actions = [[action[column] if not isinstance(action[column], list) else ", ".join(action[column])
                for column in ACTION_COLUMNS] for action in record["resolved"]]
    actions_table = ("<table><tr>" + "".join(f"<th>{column}</th>" for column in ACTION_COLUMNS) + "</tr>"
                     + rows_html(actions) + "</table>")
    statements = [f"{player}: {data['reply']['public_statement']}" for player, data in record["players"].items()
                  if data["reply"]]
    diplomacy = record["diplomacy"]
    deals = ([f"Offer {offer['id']} from {offer['sender']} to {', '.join(offer['to'])}: {offer['terms']}"
              for offer in diplomacy["offers"]]
             + [f"Agreement {agreement['id']} between {', '.join(agreement['parties'])}: {agreement['terms']}"
                for agreement in diplomacy["agreements_formed"]]
             + [f"Violated: {agreement_id}" for agreement_id in diplomacy["violated"]]
             + ([f"Outside proposal {diplomacy['proposal']['id']}: {diplomacy['proposal']['terms']}"]
                if diplomacy["proposal"] else []))
    changes = [f"{change['actor']}: {change['old_profile']} → {change['new_profile']} ({change['cause']})"
               for change in record["leadership_changes"]]
    regimes = ", ".join(f"{arena} {values['regime']} ({values['fatalities']} killed)"
                        for arena, values in record["summary"]["arenas"].items())
    return (f'<section class="turn"><h2>{long_date(date.fromisoformat(record["date"]))}</h2>'
            f"<p><strong>Headline:</strong> {escape(record['summary']['headline'])}. {escape(regimes)}</p>"
            f"<p>{escape(narration.get('chronicle', ''))}</p><div class=\"views\">{views}</div>"
            f"<h3>Actions</h3>{actions_table}<h3>Public statements</h3>{bullet_list(statements)}"
            + (f"<h3>Diplomacy</h3>{bullet_list(deals)}" if deals else "")
            + (f"<h3>Events</h3>{bullet_list(record['random_events'])}" if record["random_events"] else "")
            + (f"<h3>Leadership changes</h3>{bullet_list(changes)}" if changes else "") + "</section>")


def build_game_page(game_dir: Path, out_html: Path) -> None:
    log = RunLog(game_dir)
    config = log.read_config()
    records = log.read_turns()
    periods = [record["turn"] for record in records]
    chart = line_chart({arena: (periods, [record["summary"]["arenas"][arena]["fatalities"] for record in records])
                        for arena in ARENAS}, "Killed per period by arena", "killed") if records else ""
    body = (f"<h1>{escape(config['experiment'])} / {escape(config['game_id'])}</h1>"
            f"<p>Model {escape(config['model'])}, seed {config['seed']}, {len(records)} periods.</p>{chart}"
            + "".join(turn_section(record) for record in records))
    out_html.parent.mkdir(parents=True, exist_ok=True)
    out_html.write_text(page(f"{config['experiment']} {config['game_id']}", body))
