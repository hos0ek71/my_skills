"""Container entry point. Inputs come from the base policy step or bootstrap constants."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile

from report import render
from spec_validator import validate
from test_gate import snapshots, verify


def main():
    repo, head, plan_file = sys.argv[1:]
    pins = json.loads(Path(plan_file).read_bytes())
    profiles = (
        ()
        if pins.get("legacy")
        else validate(
            repo=repo, **{k: pins[k] for k in ("task", "base", "spec", "head")}
        ).manifest["regression_suites"]
    )
    if "harness_self" not in profiles:
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "source"
            snapshots(repo, head, src)
            proc = subprocess.run(
                [sys.executable, "-m", "pytest", "-q", "dev-harness/tests"],
                cwd=src,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=600,
            )
            if proc.returncode:
                print(
                    json.dumps(dict(status="FAIL", reason="harness self-tests failed"))
                )
                return 1
    if pins.get("legacy"):
        print(
            json.dumps(
                dict(
                    status="BASELINE_PASS",
                    reason="existing PR; harness self-tests only",
                )
            )
        )
        return 0
    result = verify("verify-green", repo=repo, **pins)
    print(render(result))
    return 0 if result["status"] == "GREEN" else 1


if __name__ == "__main__":
    sys.exit(main())
