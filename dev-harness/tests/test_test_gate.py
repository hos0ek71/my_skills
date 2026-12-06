import pytest
from support import api, Project, NODE, OLD, GOOD, stage, put, commit


def test_linked(tmp_path):
    api("test_gate", 5)
    p = Project(tmp_path)
    result = stage(p, "verify-green")
    assert result["status"] == "GREEN", result
    assert result["cases"]["TC-1"][0]["red"] == "RED"
    assert result["cases"]["TC-1"][0]["green"] == "PASS"
    assert result["tests"] == p.tests and result["head"] == p.head
    assert len({run["id"] for run in result["runs"]}) == len(result["runs"])


def test_baseline(tmp_path):
    api("test_gate", 6)
    for i, (source, status) in enumerate([
        (GOOD.replace("== 2", "== 1"), "BASELINE_PASS"),
        (GOOD.replace("value-contract", "wrong assertion"), "INVALID_RED"),
        ("import missing_fixture_dependency\n" + GOOD, "INVALID_RED"),
        ("import pytest\n@pytest.mark.skip\ndef test_value(): pass\n", "INVALID_RED"),
        ("import pytest\n@pytest.mark.xfail\ndef test_value(): assert False\n", "INVALID_RED"),
    ]):
        root = tmp_path / str(i)
        root.mkdir()
        expectation = "baseline_protection" if status == "BASELINE_PASS" else "new_behavior"
        assert stage(Project(root, source, expectation=expectation), "verify-red")["status"] == status


def test_identity(tmp_path):
    api("test_gate", 7)
    root = tmp_path / "params"
    root.mkdir()
    param = "import pytest\n@pytest.mark.parametrize('v',[1,2])\ndef test_value(v): assert v\n"
    p = Project(root, param, nodes=[NODE+"[1]", NODE+"[2]", NODE+"[3]"])
    assert stage(p, "verify-green")["status"] not in {"PASS","GREEN"}
    for i, src in enumerate(["import pytest\n@pytest.mark.skip\ndef test_value(): pass",
                             "import pytest\n@pytest.mark.xfail\ndef test_value(): pass",
                             "class TestOther:\n    def test_value(self): pass"]):
        root = tmp_path / str(i)
        root.mkdir()
        p = Project(root, src)
        put(root, "junit.xml", '<testsuite tests="1" failures="0"/>')
        assert stage(p,"verify-green")["status"] != "GREEN"
    put(p.repo, NODE.split("::")[0], "def test_value(): pass")
    p.head = commit(p.repo, "replace red test")
    assert stage(p,"verify-green")["status"] != "GREEN"


def test_regression(tmp_path):
    api("test_gate", 8)
    for i in range(3):
        root = tmp_path / str(i)
        root.mkdir()
        replacements = {OLD:{"node":NODE,"reason":"approved equivalent assertion"}} if i==2 else {}
        p = Project(root, replacement=replacements)
        old = root / OLD.split("::")[0]
        if i==1:
            old.write_text("def test_old(): assert False\n")
        else:
            old.unlink()
        p.head = commit(root, "change old test")
        result = stage(p, "verify-green")
        assert (result["status"] == "GREEN") == (i==2), result
