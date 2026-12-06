"""PR 23 review regressions. The repository, account and CI evidence are synthetic."""

import hashlib
import io
import json
import sys
import zipfile

import pytest
from support import GOOD, NODE, Project, commit, git, put, stage


@pytest.mark.parametrize(
    "expectation,base_value", [("new_behavior", 2), ("baseline_protection", 1)]
)
def test_p1_01_reject_unexpected_baseline(tmp_path, expectation, base_value):
    project = Project(tmp_path, base_value=base_value, expectation=expectation)
    for command in ("verify-red", "verify-green"):
        result = stage(project, command)
        assert result["status"] == "INVALID_RED"
        assert result["cases"]["TC-1"][0]["red"] == "INVALID_RED"


SEARCH = {"job_search_harness", "job_search_mcp", "launcher"}


@pytest.mark.parametrize(
    "path,profiles",
    [
        ("job-serch/html-job-list-to-csv/scripts/extract.py", SEARCH),
        ("job-serch/mcp_server/start_mcp.py", SEARCH),
        ("job-serch/rank-companies/scripts/rank.py", SEARCH),
        ("plugins/chatgpt-job-search/README.md", SEARCH),
        (".github/workflows/job-search-mcp-test.yml", SEARCH),
        ("plugins/requirements.txt", {"job_pipeline", "job_motivation"}),
        (
            "plugins/.agents/plugins/marketplace.json",
            {"job_pipeline", "job_motivation"},
        ),
        (
            "resume-forme/job_pipeline/references/motivation-guide.md",
            {"job_pipeline", "job_motivation"},
        ),
        ("dev-harness/test_gate.py", {"harness_self"}),
    ],
)
def test_p1_02_dependencies(path, profiles):
    from test_gate import affected_profiles

    assert affected_profiles([path]) == profiles


def test_p1_02_refuse_omitted_suite(tmp_path):
    project = Project(tmp_path)
    put(
        tmp_path,
        "job-serch/html-job-list-to-csv/scripts/extract.py",
        "# synthetic change",
    )
    project.head = commit(tmp_path, "modify shared extractor")
    result = stage(project, "verify-green")
    assert result["status"] != "GREEN"
    assert result["reason"] == "affected profile omitted"


def next_task(project, name, base, previous=None):
    root = project.repo
    prefix = "docs/tasks/" + name
    path = f"dev-harness/tests/test_{name}.py"
    node = path + "::test_value"
    original = project.data["test_cases"][0]
    data = dict(
        project.data,
        task_id="SAMPLE-" + name.upper(),
        spec_path=prefix + ".md",
        base_sha=base,
        test_cases=[dict(original, red_expectation="baseline_protection")],
    )
    put(root, prefix + ".md", "Synthetic follow-up contract")
    put(root, prefix + ".tests.json", json.dumps(data))
    binding = {
        "cases": {
            "TC-1": [
                dict(profile="harness_self", node=node, assertion="value-contract")
            ]
        },
        "replacements": {
            previous: {"node": node, "reason": "same assertion at new location"}
        }
        if previous
        else {},
    }
    put(root, prefix + ".bindings.json", json.dumps(binding))
    spec = commit(root, name + " approval")
    put(root, path, GOOD)
    tests = commit(root, name + " test")
    head = tests
    if previous:
        (root / previous.split("::")[0]).unlink()
        head = commit(root, name + " rename")
    return node, dict(
        repo=root, task=name, base=base, spec=spec, tests=tests, head=head
    )


def test_p1_03_approved_replacement_survives_followup(tmp_path):
    from test_gate import verify

    a = Project(tmp_path)
    # B approves A's test moving. C has no replacement in its own contract.
    node_b, b = next_task(a, "b01", a.head, NODE)
    assert verify("verify-green", **b)["status"] == "GREEN"
    _, c = next_task(a, "c01", b["head"])
    result = verify("verify-green", **c)
    assert result["status"] == "GREEN", result.get("reason", result["missing"])
    # The old approval cannot cover an unapproved deletion of its successor.
    (tmp_path / node_b.split("::")[0]).unlink()
    c["head"] = commit(tmp_path, "unapproved deletion")
    result = verify("verify-green", **c)
    assert result["status"] != "GREEN"


def zipped(record):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        z.writestr("dh-result.json", json.dumps(record))
    return buffer.getvalue()


@pytest.mark.parametrize(
    "fault",
    [
        "valid",
        "advanced_main",
        "old_integration_base",
        "wrong_checkout",
        "absent",
        "task",
        "task_id",
        "base",
        "spec",
        "tests",
        "head",
        "wrong_run",
        "wrong_attempt",
        "wrong_digest",
        "empty_cases",
        "missing_run",
    ],
)
def test_p1_04_review_requires_current_ci_artifact(tmp_path, monkeypatch, fault):
    import review_gate as gate

    p = Project(tmp_path)
    pins = dict(
        task="sample",
        task_id="SAMPLE-01",
        base=p.base,
        spec=p.spec,
        tests=p.tests,
        head=p.head,
    )
    jobs = [
        ("dev-gate.yml", ["Development harness"]),
        ("security.yml", ["Security checks", "Workout with isolated PostgreSQL"]),
    ]
    pull = dict(
        head={"sha": p.head},
        base={"sha": p.base, "ref": "main"},
        state="open",
        user={"login": "author"},
    )
    main = p.base
    checkout = p.head
    if fault in {"advanced_main", "old_integration_base"}:
        git(tmp_path, "checkout", "-q", "--detach", p.base)
        put(tmp_path, "existing.txt", "change merged separately on main")
        main = commit(tmp_path, "advance main")
        git(tmp_path, "merge", "-q", "--no-ff", p.head, "-m", "test integration")
        checkout = git(tmp_path, "rev-parse", "HEAD")
        pull["merge_commit_sha"] = checkout
    repo_name = gate.REPOSITORY
    runs = [
        dict(
            path=".github/workflows/" + file,
            event="pull_request",
            head_sha=p.head,
            id=100 + i,
            run_attempt=2,
            status="completed",
            conclusion="success",
            repository={"full_name": repo_name},
            pull_requests=[dict(number=23, base=pull["base"], head=pull["head"])],
        )
        for i, (file, _) in enumerate(jobs)
    ]
    replay = dict(
        pins,
        status="GREEN",
        missing=[],
        cases={
            "TC-1": [
                dict(node=NODE, red="RED", green="PASS", assertion="value-contract")
            ]
        },
        runs=[
            dict(
                id="local-red",
                sha=p.tests,
                profile="harness_self",
                status="FAIL",
                collection=False,
                exit_code=1,
                collected=[NODE],
                outcomes={NODE: "RED"},
            ),
            dict(
                id="local-green",
                sha=p.head,
                profile="harness_self",
                status="PASS",
                collection=False,
                exit_code=0,
                collected=[NODE],
                outcomes={NODE: "PASS"},
            ),
        ],
    )
    evidence = dict(
        replay,
        ci_run_id=100,
        ci_run_attempt=2,
        pr=23,
        integration_base=p.base if fault == "old_integration_base" else main,
        checkout_sha=p.base if fault == "wrong_checkout" else checkout,
        runs=[dict(row, id="ci-" + row["id"]) for row in replay["runs"]],
    )
    if fault in pins:
        evidence[fault] = "wrong"
    if fault == "wrong_attempt":
        evidence["ci_run_attempt"] = 1
    if fault == "empty_cases":
        evidence["cases"] = {}
    if fault == "missing_run":
        evidence["runs"] = evidence["runs"][:1]
    archive = zipped(evidence)
    artifact = dict(
        id=42,
        name="dh-validation-100-2",
        expired=False,
        size_in_bytes=len(archive),
        digest="sha256:" + hashlib.sha256(archive).hexdigest(),
        workflow_run=dict(id=100, head_sha=p.head),
    )
    if fault == "wrong_run":
        artifact["workflow_run"]["id"] = 99
    if fault == "wrong_digest":
        artifact["digest"] = "sha256:" + "0" * 64

    def pages(path, field=None):
        if path.startswith("actions/runs?"):
            return runs
        if "/jobs?" in path:
            i = int(path.split("/")[2]) - 100
            return [
                dict(id=n + 1, name=name, status="completed", conclusion="success")
                for n, name in enumerate(jobs[i][1])
            ]
        if "/artifacts" in path:
            return [] if fault == "absent" else [artifact]
        return []

    def download(args, **kwargs):
        assert args[-1].endswith("/actions/artifacts/42/zip")
        from subprocess import CompletedProcess

        return CompletedProcess(args, 0, archive)

    def metadata(path):
        if path == "pulls/23":
            return pull
        if path.startswith("git/commits/"):
            assert path == "git/commits/" + checkout
            return {"parents": [{"sha": main}, {"sha": p.head}]}
        assert path == "branches/main"
        return {"protected": False, "commit": {"sha": main}}

    monkeypatch.setattr(gate, "api", metadata)
    monkeypatch.setattr(gate, "flat_pages", pages)
    monkeypatch.setattr(
        gate,
        "github_reviews",
        lambda *args: [
            dict(
                authorized=True,
                author="reviewer",
                state="APPROVED",
                spec=p.spec,
                head=p.head,
                findings=[],
                resolved=[],
            )
        ],
    )
    monkeypatch.setattr(gate, "verify_tests", lambda *args: replay)
    # Only replace the GitHub binary download. Git still runs against the fixture repository.
    import subprocess

    original = subprocess.run
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda args, **kw: (
            download(args, **kw) if args[0] == "gh" else original(args, **kw)
        ),
    )
    result = gate.verify(23, tests=p.tests, **p.args())
    assert result["status"] == (
        "PASS" if fault in {"valid", "advanced_main"} else "NEEDS_VERIFICATION"
    )


def test_p1_05_legacy_head_without_harness(tmp_path, monkeypatch, capsys):
    import ci_check
    import ci_plan

    git(tmp_path, "init", "-q")
    put(tmp_path, "app.py", "# Synthetic existing PR")
    head = commit(tmp_path, "pre-harness head")
    monkeypatch.setattr(
        ci_plan,
        "api",
        lambda path: (
            {"merged_at": "2026-05-02"}
            if path == "pulls/23"
            else {
                "base": {"sha": head},
                "head": {"sha": head},
                "created_at": "2026-05-01",
            }
        ),
    )
    plan = ci_plan.plan(tmp_path, 22, head, head)
    plan_file = tmp_path / "plan.json"
    plan_file.write_text(json.dumps(plan))
    monkeypatch.setattr(
        sys, "argv", ["ci_check.py", str(tmp_path), head, str(plan_file)]
    )
    assert ci_check.main() == 0
    assert json.loads(capsys.readouterr().out)["status"] == "NOT_APPLICABLE"
