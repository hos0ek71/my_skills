"""Private subprocess adapter. Export identifiers and outcomes, never assertion values."""

import json
import sys
from pathlib import Path

import pytest


class Observer:
    def __init__(self, markers):
        self.markers = markers
        self.nodes = []
        self.phases = {}
        self.invalid = False
        self.matched = {}

    def pytest_collection_finish(self, session):
        self.nodes = [t.nodeid for t in session.items]
        for item in session.items:
            item.user_properties.append(("dh_node", item.nodeid))

    def pytest_deselected(self, items):
        self.invalid = True

    def pytest_collectreport(self, report):
        if report.failed or report.skipped:
            self.invalid = True

    @pytest.hookimpl(hookwrapper=True)
    def pytest_runtest_makereport(self, item, call):
        outcome = yield
        rep = outcome.get_result()
        status = rep.outcome
        if hasattr(rep, "wasxfail"):
            status = "xpass" if rep.passed else "xfail"
        elif rep.failed and call.when == "call" and call.excinfo is not None:
            exc = call.excinfo.value
            if isinstance(exc, AssertionError):
                message = str(exc).splitlines()
                if message and message[0] in self.markers.get(item.nodeid, []):
                    self.matched[item.nodeid] = message[0]
                    status = "expected_assertion"
        if call.when in self.phases.setdefault(item.nodeid, {}):
            self.invalid = True
        self.phases[item.nodeid][call.when] = status


if __name__ == "__main__":
    config = json.loads(Path(sys.argv[1]).read_text())
    observer = Observer(config["markers"])
    sys.path[:0] = [str(Path.cwd()), config["root"]]
    rc = pytest.main(config["argv"], plugins=[observer])
    Path(config["out"]).write_text(
        json.dumps(
            dict(
                nodes=observer.nodes,
                phases=observer.phases,
                invalid=observer.invalid,
                matched=observer.matched,
            )
        )
    )
    sys.exit(rc)
