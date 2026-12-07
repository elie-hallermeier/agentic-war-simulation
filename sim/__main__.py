import argparse
import json
import sys
from pathlib import Path

from sim.batch import keep_awake, load_experiment, run_experiment
from sim.content import load_content, validate_content
from sim.llm import LLMClient, ServerUnavailable, openai_send
from sim.probe import probe_umpire
from sim.runlog import RunLog


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m sim")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="run an experiment file; rerun the same command to resume")
    run.add_argument("experiment")
    run.add_argument("--config", default="config")
    run.add_argument("--runs", default="runs")
    probe = commands.add_parser("probe", help="re-ask the umpire about one saved period")
    probe.add_argument("game_dir")
    probe.add_argument("--turn", type=int, required=True)
    probe.add_argument("--repeats", type=int, default=10)
    probe.add_argument("--model")
    probe.add_argument("--base-url")
    probe.add_argument("--config", default="config")
    check = commands.add_parser("check-content", help="validate a config folder")
    check.add_argument("config_dir", nargs="?", default="config")
    args = parser.parse_args(argv)

    if args.command == "check-content":
        errors = validate_content(load_content(Path(args.config_dir)))
        print("\n".join(errors) if errors else "Content is valid.")
        return 1 if errors else 0

    content = load_content(Path(args.config))
    if args.command == "run":
        if errors := validate_content(content):
            print("Content is invalid; fix it before running:\n" + "\n".join(errors))
            return 1
        experiment = load_experiment(Path(args.experiment))
        client = LLMClient(openai_send(experiment.base_url, experiment.model, max_tokens=experiment.max_tokens,
                                       extra_body=experiment.extra_body))
        awake = keep_awake()
        try:
            print(run_experiment(experiment, content, client, Path(args.runs)))
            return 0
        except ServerUnavailable as error:
            print(f"Model server unavailable; rerun the same command to resume. ({error})")
            return 2
        except ValueError as error:
            print(error)
            return 1
        finally:
            if awake:
                awake.terminate()

    config = RunLog(Path(args.game_dir)).read_config()
    client = LLMClient(openai_send(args.base_url or config["base_url"], args.model or config["model"],
                                   extra_body=config.get("extra_body")))
    print(json.dumps(probe_umpire(Path(args.game_dir), args.turn, args.repeats, client, content), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
