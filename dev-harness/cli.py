"""Development Harness command line."""

import argparse
from pathlib import Path
import subprocess
import sys

import report
import review_gate
import spec_validator
import test_gate


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ["validate-spec", "verify-red", "verify-green", "verify-review"]:
        p = commands.add_parser(command)
        p.add_argument("--repo", type=Path, default=Path.cwd())
        for key in ["task", "base", "spec", "head"]:
            p.add_argument("--" + key, required=True)
        if command != "validate-spec":
            p.add_argument("--tests", required=True)
        if command == "verify-review":
            p.add_argument("--pr", type=int, required=True)
        p.add_argument("--format", choices=["json", "markdown"], default="json")
    args = vars(parser.parse_args(argv))
    command = args.pop("command")
    fmt = args.pop("format")
    try:
        if command == "validate-spec":
            contract = spec_validator.validate(**args)
            result = dict(
                status="PASS",
                task_id=contract.manifest["task_id"],
                requirements=contract.manifest["requirements"],
                **{k: args[k] for k in ("base", "spec", "head")},
            )
        elif command == "verify-review":
            spec_validator.require(args["pr"] > 0, "invalid PR number")
            result = review_gate.verify(**args)
        else:
            result = test_gate.verify(command, **args)
    except ValueError:
        result = dict(status="FAIL", reason="contract or revision mismatch")
    except (spec_validator.Missing, OSError, subprocess.TimeoutExpired):
        result = dict(
            status="NEEDS_VERIFICATION",
            reason="Git, process or GitHub evidence unavailable",
        )
    print(report.render(result, fmt))
    if result["status"] == "NEEDS_VERIFICATION":
        return 3
    return 0 if result["status"] in {"PASS", "RED", "BASELINE_PASS", "GREEN"} else 1


if __name__ == "__main__":
    sys.exit(main())
