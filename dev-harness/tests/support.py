import importlib
import json
import os
from pathlib import Path
import subprocess
import sys

HARNESS = Path(__file__).resolve().parents[1]
ROOT = HARNESS.parent
sys.path.insert(0, str(HARNESS))


def api(module, number):
    # The initial design has no entry points. This is the approved bootstrap RED.
    assert (HARNESS / (module + ".py")).is_file(), f"DH01-{number}-API"
    return importlib.import_module(module)


def git(repo, *args):
    env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
    return subprocess.check_output(["git", "-c", "user.name=Fixture", "-c",
                                   "user.email=fixture@example.invalid", *args],
                                  cwd=repo, env=env, text=True).strip()


def put(root, path, content):
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content)


def commit(repo, message):
    git(repo, "add", ".")
    git(repo, "commit", "-qm", message)
    return git(repo, "rev-parse", "HEAD")


NODE = "dev-harness/tests/test_value.py::test_value"
OLD = "dev-harness/tests/test_old.py::test_old"
GOOD = "from value import value\n\ndef test_value():\n    assert value() == 2, 'value-contract'\n"
DOC = "docs/tasks/sample"


class Project:
    def __init__(self, repo, source=GOOD, base_value=1, old=True, nodes=None, replacement=None,
                 expectation="new_behavior"):
        self.repo = repo
        git(repo, "init", "-q")
        put(repo, "value.py", f"def value(): return {base_value}\n")
        if old:
            put(repo, OLD.split("::")[0], "def test_old(): assert True\n")
        self.base = commit(repo, "base")
        real = ROOT / "docs/tasks/dev-harness-foundation.tests.json"
        self.data = json.loads(real.read_text())
        self.data.update(task_id="SAMPLE-01", spec_path=DOC + ".md", base_sha=self.base,
                         regression_suites=["harness_self"])
        self.data["requirements"] = [dict(id="AC-1", description="value")]
        for key, entry in self.data["categories"].items():
            entry.update(applicability="applicable" if key == "normal" else "not_applicable",
                         reason="fixture scope")
        self.data["test_cases"] = [dict(self.data["test_cases"][1], id="TC-1",
                                        requirements=["AC-1"], categories=["normal"],
                                        red_expectation=expectation)]
        self.binding = {"cases":{"TC-1":[dict(profile="harness_self", node=node,
                                              assertion="value-contract") for node in nodes or [NODE]]},
                        "replacements":replacement or {}}
        put(repo, DOC + ".md", "Synthetic value contract\n")
        self.write_contract()
        self.spec = commit(repo, "contract")
        put(repo, NODE.split("::")[0], source)
        self.tests = commit(repo, "tests")
        put(repo, "value.py", "def value(): return 2\n")
        self.head = commit(repo, "implementation") if base_value != 2 else self.tests

    def write_contract(self):
        for suffix, data in [(".tests.json", self.data), (".bindings.json", self.binding)]:
            put(self.repo, DOC + suffix, json.dumps(data))

    def args(self):
        return dict(repo=self.repo, task="sample", base=self.base, spec=self.spec, head=self.head)


def stage(p, command):
    from test_gate import verify
    return verify(command, tests=p.tests, **p.args())
