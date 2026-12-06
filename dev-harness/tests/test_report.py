import json
import pytest
from support import api, Project, NODE


def test_safe(tmp_path):
    report = api("report", 12)
    import test_gate
    from spec_validator import check_bindings
    p = Project(tmp_path)
    for node in ["../unsafe.py::test_a", "outside.py::test_x", NODE+";echo", "/tmp/test_a.py::test_it"]:
        with pytest.raises(ValueError):
            check_bindings(p.data, {"cases":{"TC-1":[dict(profile="harness_self",node=node,
                                                         assertion="value-contract")]},"replacements":{}})
    for url in ["postgresql://postgres@outside.invalid/postgres",
                "postgresql://postgres@127.0.0.1:5432/production"]:
        with pytest.raises(ValueError):
            test_gate.workout_environment(url)
    assert test_gate.workout_environment("postgresql://postgres@127.0.0.1:5555/postgres")
    # Timeout, or a nonzero/incomplete process without collection or teardown.
    assert test_gate.classify_run({}, -1, True) != "PASS"
    assert test_gate.classify_run({}, 0, False) != "PASS"
    r = {"status":"NEEDS_VERIFICATION","task_id":"DH-01","runs":[], "stderr":"private sentinel"}
    for fmt in ["json","markdown"]:
        rendered=report.render(r,fmt)
        assert "private sentinel" not in rendered and "NEEDS_VERIFICATION" in rendered
    assert json.loads(report.render(r,"json"))["status"] == r["status"]
