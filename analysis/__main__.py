import argparse
import sys
from pathlib import Path

from analysis.reader import build_game_page
from analysis.report import build_report
from analysis.tables import build_tables


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m analysis")
    commands = parser.add_subparsers(dest="command", required=True)
    tables = commands.add_parser("tables", help="turn run folders into CSV tables")
    tables.add_argument("runs")
    tables.add_argument("--out", default="tables")
    report = commands.add_parser("report", help="build the HTML report from the tables")
    report.add_argument("tables")
    report.add_argument("--runs", default="runs")
    report.add_argument("--out", default="reports/report.html")
    read = commands.add_parser("read", help="build a reader page for one game")
    read.add_argument("game_dir")
    read.add_argument("--out", required=True)
    args = parser.parse_args(argv)

    if args.command == "tables":
        build_tables(Path(args.runs), Path(args.out))
    elif args.command == "report":
        build_report(Path(args.tables), Path(args.out), Path(args.runs))
    else:
        build_game_page(Path(args.game_dir), Path(args.out))
    print(f"Wrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
