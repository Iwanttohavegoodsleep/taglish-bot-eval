import argparse

import uvicorn
import yaml

from .db import Database, breakdown, percent
from .llm import port, run_clients
from .runner import run_suite
from .suites import load_suite


def main() -> int:
    parser = argparse.ArgumentParser(prog="taglish-eval")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("serve")
    run = commands.add_parser("run")
    run.add_argument("suite")
    run.add_argument("--fail-under", type=float, default=100, metavar="PERCENT")
    args = parser.parse_args()
    if args.command == "serve":
        uvicorn.run("taglish_eval.app:app", host="0.0.0.0", port=port())
        return 0
    if not 0 <= args.fail_under <= 100:
        parser.error("--fail-under must be between 0 and 100")
    try:
        suite = load_suite(args.suite)
    except (ValueError, OSError, yaml.YAMLError) as exc:
        parser.error(str(exc))
    db = Database()
    db.initialize()
    run_id = run_suite(suite, *run_clients(), db)
    data, results = db.run(run_id)
    for result in results:
        status = "PASS" if result["passed"] else "FAIL"
        flags = ", ".join(result["flags"])
        print(
            f"{status} {result['case_id']} ({result['latency_ms']} ms) {flags} {result['reason']}".rstrip()
        )
    rate = percent(data["passed"], data["total"])
    print(
        f"Run #{run_id} ({data['status']})  {data['passed']}/{data['total']} passed ({rate:g}%)"
    )
    for field, groups in breakdown(results).items():
        print(f"By {field}")
        for group in groups:
            print(
                f"  {group['label']}: {group['passed']}/{group['total']} ({group['rate']:g}%)"
            )
    return int(data["status"] != "done" or rate < args.fail_under)
