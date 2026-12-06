from support import Project, commit, git, put, stage
from test_review_gate import B, FIND, decide, observation


def test_critical_finding_can_be_reverified_by_a_new_reviewer():
    import review_gate
    from test_review_gate import F, NODE

    prior = observation("CHANGES_REQUESTED", B, findings=[FIND])
    later = observation(
        author="second", resolved=[dict(id=FIND["id"], fix=F, nodes=[NODE])]
    )
    assert decide(review_gate, [prior, later])["status"] == "PASS"


def test_gate_rejects_executable_in_spec_commit(tmp_path):
    p = Project(tmp_path)
    git(p.repo, "checkout", "--detach", p.spec)
    put(p.repo, "docs/tasks/evidence/sample.py", "def value(): return 2\n")
    p.spec = commit(p.repo, "premature source")
    put(p.repo, "dev-harness/tests/test_value.py", "def test_value(): pass\n")
    p.tests = p.head = commit(p.repo, "test")
    assert stage(p, "verify-green")["status"] != "GREEN"


def test_nested_process_has_no_operational_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "synthetic-value")
    source = (
        "import os\nfrom value import value\n\ndef test_value():\n"
        "    assert 'DATABASE_URL' not in os.environ\n"
        "    assert value() == 2, 'value-contract'\n"
    )
    assert stage(Project(tmp_path, source), "verify-green")["status"] == "GREEN"
