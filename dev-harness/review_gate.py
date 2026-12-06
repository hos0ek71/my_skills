"""Read-only PR, Actions and submitted-review evidence. Never merge a pull request."""

import hashlib
import io
import json
import re
import subprocess
import zipfile

from spec_validator import Missing, ancestor, decode, git, require, valid_sha, validate
from test_gate import diff_paths, required_workflows, safe_node, verify as verify_tests

REPOSITORY = "hos0ek71/my_skills"
REVIEW_MARK = "dh-review-v1"
FID = re.compile(r"[A-Z][A-Z0-9-]{1,63}")
RANK = ["P0", "P1", "P2", "P3"]


def api(suffix, pages=False):
    args = ["gh", "api"]
    if pages:
        args += ["--paginate", "--slurp"]
    args += ["repos/" + REPOSITORY + "/" + suffix]
    proc = subprocess.run(args, capture_output=True, timeout=60)
    if proc.returncode:
        raise Missing("GitHub read unavailable")
    return decode(proc.stdout)


def flat_pages(suffix, field=None):
    return [
        item for page in api(suffix, True) for item in (page[field] if field else page)
    ]


def latest_run(path, runs, accepted):
    candidates = (
        r
        for r in runs
        if r["path"] == ".github/workflows/" + path
        and r["head_sha"] in accepted
        and r["event"] == "pull_request"
        and r["repo_ok"]
        and r["pr_ok"]
    )
    return max(
        candidates, key=lambda r: (r["id"], r.get("run_attempt", 1)), default=None
    )


def check_runs(required, runs, accepted):
    for path, jobs in required.items():
        run = latest_run(path, runs, accepted)
        if not run:
            return False
        if run["status"] != "completed" or run["conclusion"] != "success":
            return False
        for name in jobs:
            matches = [j for j in run["jobs"] if j["name"] == name]
            if (
                len(matches) != 1
                or matches[0]["status"] != "completed"
                or matches[0]["conclusion"] != "success"
            ):
                return False
    return True


def run_evidence(record):
    # Collection order, local UUIDs and runtimes may differ across replay hosts.
    # Compare every observed node and outcome for every process, including RED.
    fields = ("sha", "profile", "collection", "exit_code", "status", "outcomes")
    evidence = []
    ids = set()
    for run in record["runs"]:
        require(
            isinstance(run["id"], str) and run["id"] and run["id"] not in ids,
            "missing or repeated execution ID",
        )
        ids.add(run["id"])
        row = {key: run[key] for key in fields}
        row["collected"] = sorted(run["collected"])
        evidence.append(json.dumps(row, sort_keys=True))
    require(evidence, "missing process evidence")
    return sorted(evidence)


def verified_artifact(run, pins, replay):
    if not run or replay.get("status") != "GREEN":
        return None
    try:
        run_id, attempt = run["id"], run["run_attempt"]
        name = f"dh-validation-{run_id}-{attempt}"
        artifacts = flat_pages(
            f"actions/runs/{run_id}/artifacts?per_page=100", "artifacts"
        )
        matches = [a for a in artifacts if a["name"] == name]
        require(len(matches) == 1, "current artifact unavailable")
        artifact = matches[0]
        source = artifact["workflow_run"]
        require(
            source["id"] == run_id
            and source["head_sha"] == run["head_sha"]
            and artifact["expired"] is False,
            "artifact source mismatch",
        )
        require(
            type(artifact["id"]) is int
            and 0 < artifact["size_in_bytes"] <= 8 * 1024 * 1024,
            "invalid artifact metadata",
        )
        response = subprocess.run(
            ["gh", "api", f"repos/{REPOSITORY}/actions/artifacts/{artifact['id']}/zip"],
            capture_output=True,
            timeout=60,
        )
        raw = response.stdout
        require(
            response.returncode == 0
            and len(raw) == artifact["size_in_bytes"]
            and "sha256:" + hashlib.sha256(raw).hexdigest() == artifact["digest"],
            "artifact download mismatch",
        )
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            require(
                archive.namelist() == ["dh-result.json"]
                and archive.infolist()[0].file_size <= 32 * 1024 * 1024,
                "unexpected artifact contents",
            )
            record = decode(archive.read("dh-result.json"))
        expected = dict(
            pins, ci_run_id=run_id, ci_run_attempt=attempt, status="GREEN", missing=[]
        )
        require(
            all(record[key] == value for key, value in expected.items()),
            "different CI contract",
        )
        require(
            replay["cases"]
            and record["cases"] == replay["cases"]
            and run_evidence(record) == run_evidence(replay),
            "incomplete CI evidence",
        )
        return dict(
            id=artifact["id"], run_id=run_id, attempt=attempt, digest=artifact["digest"]
        )
    except (
        ValueError,
        KeyError,
        TypeError,
        RuntimeError,
        OSError,
        Missing,
        subprocess.TimeoutExpired,
        zipfile.BadZipFile,
    ):
        return None


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()[:20]


def decide(pr, head, base, spec, author, checks_ok, reviews, fixes, passing):
    ledger = {}
    latest = {}
    incomplete = False
    for review in reviews:
        if not review["authorized"]:
            continue
        if review.get("invalid"):
            incomplete = True
        independent = review["author"] != author and review.get("independent", True)
        if independent and review["state"] == "CHANGES_REQUESTED":
            # Structured findings carry their own cross-review resolution history.
            latest[review["author"]] = (
                "REVIEWED" if review["findings"] else "CHANGES_REQUESTED"
            )
        if (
            independent
            and review["spec"] == spec
            and review["head"] == head
            and review["state"] == "APPROVED"
        ):
            latest[review["author"]] = "APPROVED"
        for item in review["findings"]:
            required = (
                "id",
                "severity",
                "ac",
                "location",
                "condition",
                "impact",
                "evidence",
                "node",
            )
            if not isinstance(item, dict) or not all(
                isinstance(item.get(k), str) and item[k] for k in required
            ):
                incomplete = True
                continue
            if not FID.fullmatch(item["id"]) or item["severity"] not in RANK:
                incomplete = True
                continue
            rec = ledger.setdefault(
                item["id"],
                dict(
                    id=item["id"],
                    first_head=review["head"],
                    severity=item["severity"],
                    observations=[],
                    status="OPEN",
                ),
            )
            rec["severity"] = min(rec["severity"], item["severity"], key=RANK.index)
            rec["status"] = "OPEN"
            # Source review ID resolves the original location, impact, evidence and condition.
            # Only public identifiers and a stable scenario fingerprint leave the process.
            obs = dict(
                review=review["id"],
                head=review["head"],
                ac=item["ac"] if re.fullmatch("AC-[0-9]+", item["ac"]) else "contract",
                node=safe_node(item["node"]),
                scenario=digest(
                    json.dumps(
                        [
                            item[k]
                            for k in ("location", "condition", "impact", "evidence")
                        ]
                    )
                ),
            )
            if obs not in rec["observations"]:
                rec["observations"].append(obs)
        if not independent or review["spec"] != spec or review["state"] == "DISMISSED":
            continue
        for resolution in review["resolved"]:
            if not isinstance(resolution, dict):
                incomplete = True
                continue
            rec = ledger.get(resolution.get("id"))
            nodes = resolution.get("nodes")
            if (
                not rec
                or not isinstance(nodes, list)
                or not all(isinstance(n, str) for n in nodes)
            ):
                continue
            expected = {o["node"] for o in rec["observations"]}
            fix = resolution.get("fix")
            if (
                review["head"] == head
                and valid_sha(fix)
                and fix in fixes
                and fix not in {o["head"] for o in rec["observations"]}
                and expected <= set(nodes) <= passing
            ):
                rec.update(
                    status="RESOLVED",
                    fix=fix,
                    verified_head=head,
                    nodes=sorted(expected),
                )
    opened = any(
        f["status"] == "OPEN" and f["severity"] in ("P0", "P1") for f in ledger.values()
    )
    if opened or "CHANGES_REQUESTED" in latest.values():
        status = "CHANGES_REQUESTED"
    elif not incomplete and checks_ok and "APPROVED" in latest.values():
        status = "PASS"
    else:
        status = "NEEDS_VERIFICATION"
    return dict(
        pr=pr,
        base=base,
        spec=spec,
        head=head,
        status=status,
        checks_ok=checks_ok,
        findings=list(ledger.values()),
        independent_approval="APPROVED" in latest.values(),
    )


def github_reviews(pr, head, implementers):
    reviews = []
    permissions = {}
    for row in flat_pages(f"pulls/{pr}/reviews?per_page=100"):
        user = row["user"]["login"]
        if row["state"] == "PENDING" or not valid_sha(row.get("commit_id")):
            continue
        if user not in permissions:
            permission = api("collaborators/" + user + "/permission")["permission"]
            permissions[user] = permission in {"admin", "maintain", "write"}
        body = row.get("body") or ""
        match = re.search(
            r"(?ms)^" + REVIEW_MARK + r"\s*\n```json\n(.+?)\n```\s*$", body
        )
        obj = {}
        malformed = False
        if match:
            try:
                obj = decode(match.group(1))
                require(
                    isinstance(obj, dict)
                    and valid_sha(obj.get("spec"))
                    and isinstance(obj.get("findings"), list)
                    and isinstance(obj.get("resolved"), list),
                    "invalid review record",
                )
            except ValueError:
                obj = {}
                malformed = True
        reviews.append(
            dict(
                id=row["id"],
                author=user,
                authorized=permissions[user],
                independent=user not in implementers,
                state=row["state"],
                head=row["commit_id"],
                spec=obj.get("spec"),
                findings=obj.get("findings", []),
                resolved=obj.get("resolved", []),
                invalid=malformed,
            )
        )
    return reviews


def verify(pr, repo, task, base, spec, head, tests):
    contract = validate(repo, task, base, spec, head)
    pull = api(f"pulls/{pr}")
    event_base = pull["base"]["sha"]
    branch = api("branches/" + pull["base"]["ref"])
    integration_base = branch["commit"]["sha"]
    if pull["head"]["sha"] != head or pull["state"] != "open":
        raise Missing("current PR revisions differ")
    ancestor(repo, base, integration_base)
    ancestor(repo, event_base, integration_base)
    accepted = {head}
    checkout_sha = head
    merge = pull.get("merge_commit_sha")
    if valid_sha(merge):
        parents = [p["sha"] for p in api("git/commits/" + merge)["parents"]]
        if parents != [integration_base, head]:
            raise Missing("current integration commit is unavailable")
        accepted.add(merge)
        checkout_sha = merge
    fork = git(repo, "merge-base", integration_base, head).decode().strip()
    paths = diff_paths(repo, fork, head)
    workflows = required_workflows(paths)
    runs = []
    for sha in accepted:
        for run in flat_pages(
            "actions/runs?event=pull_request&per_page=100&head_sha=" + sha,
            "workflow_runs",
        ):
            if run["path"].split("/")[-1] not in workflows:
                continue
            same = any(
                p["number"] == pr
                and p["base"]["sha"] == event_base
                and p["head"]["sha"] == head
                for p in run["pull_requests"]
            )
            run["pr_ok"] = same
            run["repo_ok"] = run["repository"]["full_name"] == REPOSITORY
            run["jobs"] = flat_pages(
                f"actions/runs/{run['id']}/attempts/{run['run_attempt']}/jobs?per_page=100",
                "jobs",
            )
            runs.append(run)
    checks = check_runs(workflows, runs, accepted)
    protected = branch.get("protection", {}).get("required_status_checks", {})
    # Unrecognized required contexts need an independently verified provider/run.
    known = {name for names in workflows.values() for name in names}
    known_contexts = set(protected.get("contexts", [])) <= known
    if branch["protected"]:
        # Include ruleset checks that the basic branch endpoint may omit.
        # A required check outside the verified Actions jobs needs separate evidence.
        response = subprocess.run(
            [
                "gh",
                "pr",
                "checks",
                str(pr),
                "--repo",
                REPOSITORY,
                "--required",
                "--json",
                "name,state,link",
            ],
            capture_output=True,
            timeout=60,
        )
        links = {
            j["html_url"]
            for run in runs
            if run["repo_ok"] and run["pr_ok"]
            for j in run["jobs"]
            if j["status"] == "completed" and j["conclusion"] == "success"
        }
        known_contexts = (
            known_contexts
            and response.returncode == 0
            and all(
                entry["state"] == "SUCCESS" and entry["link"] in links
                for entry in (
                    decode(response.stdout) if response.returncode == 0 else []
                )
            )
        )
    trusted = not any(".github/workflows/" + w in paths for w in workflows)
    authors = {pull["user"]["login"]}
    for c in flat_pages(f"pulls/{pr}/commits?per_page=100"):
        for k in ("author", "committer"):
            if c.get(k):
                authors.add(c[k]["login"])
    events = github_reviews(pr, head, authors)
    fixes = set()
    for event in events:
        eligible = []
        for item in event["resolved"]:
            if not isinstance(item, dict) or not valid_sha(item.get("fix")):
                continue
            try:
                ancestor(repo, item["fix"], head)
                for previous in events:
                    if any(
                        isinstance(f, dict) and f.get("id") == item.get("id")
                        for f in previous["findings"]
                    ):
                        ancestor(repo, previous["head"], item["fix"])
            except (Missing, ValueError):
                continue
            fixes.add(item["fix"])
            eligible.append(item)
        event["resolved"] = eligible
    current = verify_tests("verify-green", repo, task, base, spec, head, tests)
    artifact = verified_artifact(
        latest_run("dev-gate.yml", runs, accepted),
        dict(
            task=task,
            task_id=contract.manifest["task_id"],
            pr=pr,
            base=base,
            spec=spec,
            tests=tests,
            head=head,
            integration_base=integration_base,
            checkout_sha=checkout_sha,
        ),
        current,
    )
    passing = (
        {
            node
            for run in current.get("runs", [])
            if run["sha"] == head
            for node, s in run["outcomes"].items()
            if s == "PASS"
        }
        if artifact
        else set()
    )
    result = decide(
        pr,
        head,
        base,
        spec,
        pull["user"]["login"],
        checks and trusted and known_contexts and bool(artifact),
        events,
        fixes,
        passing,
    )
    result.update(
        task_id=contract.manifest["task_id"],
        tests=tests,
        checks_ok=checks and known_contexts and bool(artifact),
        ci_artifact=artifact,
        checkout_sha=checkout_sha,
        integration_base=integration_base,
        execution_status=current["status"],
        bootstrap_or_changed_workflow=not trusted,
        branch_protected=branch["protected"],
        actions=[
            dict(
                id=r["id"],
                sha=r["head_sha"],
                workflow=r["path"],
                status=r["conclusion"],
                jobs=[
                    dict(id=j["id"], name=j["name"], status=j["conclusion"])
                    for j in r["jobs"]
                ],
            )
            for r in runs
        ],
        requirements=contract.manifest["requirements"],
    )
    if current:
        for key in ("runs", "cases", "mapping", "documents", "missing", "test_files"):
            if key in current:
                result[key] = current[key]
    result["security"] = (
        "PASS"
        if check_runs({"security.yml": workflows["security.yml"]}, runs, accepted)
        else "NEEDS_VERIFICATION"
    )
    fresh = api(f"pulls/{pr}")
    latest_base = api("branches/" + fresh["base"]["ref"])["commit"]["sha"]
    if (
        fresh["head"]["sha"],
        fresh["base"]["sha"],
        latest_base,
        fresh.get("merge_commit_sha"),
    ) != (head, event_base, integration_base, merge):
        result["status"] = "NEEDS_VERIFICATION"
    return result
