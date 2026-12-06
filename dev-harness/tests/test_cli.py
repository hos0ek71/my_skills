import json
import subprocess
import sys
from support import HARNESS, ROOT, Project


def test_documents():
    for name in ["docs/TEST_POLICY.md", "docs/tasks/TEMPLATE.md", ".github/pull_request_template.md",
                 "dev-harness/templates/task.tests.schema.json", "docs/tasks/dev-harness-foundation.md"]:
        assert (ROOT / name).is_file()
    example = json.loads((HARNESS / "templates/task.tests.example.json").read_text())
    assert example["task_id"].startswith("EXAMPLE") and example["base_sha"] == "0" * 40


def test_cli_exits(tmp_path):
    p = Project(tmp_path)
    args = [sys.executable, str(HARNESS / "cli.py"), "validate-spec"]
    for key, value in p.args().items():
        args.extend(["--" + key, str(value)])
    valid = subprocess.run(args, capture_output=True)
    assert valid.returncode == 0 and json.loads(valid.stdout)["status"] == "PASS"
    assert subprocess.run(args + ["--shell", "false"], capture_output=True).returncode == 2
    assert subprocess.run(args[:-1] + ["f"*40], capture_output=True).returncode != 0
