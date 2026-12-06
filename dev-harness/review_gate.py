"""Read-only PR, Actions and submitted-review evidence. Never merge a pull request."""

import hashlib
import json
import re
import subprocess

from spec_validator import Missing, ancestor, decode, require, valid_sha, validate
from test_gate import diff_paths, safe_node, verify as verify_tests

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


def check_runs(required, runs, accepted):
    for path, jobs in required.items():
        candidates = [
            r
            for r in runs
            if r["path"] == ".github/workflows/" + path
            and r["head_sha"] in accepted
            and r["event"] == "pull_request"
            and r["repo_ok"]
            and r["pr_ok"]
        ]
        if not candidates:
            return False
        run = max(candidates, key=lambda r: (r["id"], r.get("run_attempt", 1)))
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


def required_workflows(paths):
    workflows = {
        "security.yml": ["Security checks", "Workout with isolated PostgreSQL"],
        "dev-gate.yml": ["Development harness"],
    }
    if any(
        p.startswith(("job-serch/", "plugins/chatgpt-job-search/"))
        or p in {".gitignore", ".github/workflows/job-search-mcp-test.yml"}
        for p in paths
    ):
        workflows["job-search-mcp-test.yml"] = ["test"]
    if any(
        p.startswith("job-serch/") or p == ".github/workflows/job-serch-harness.yml"
        for p in paths
    ):
        workflows["job-serch-harness.yml"] = ["contract-tests"]
    if any(
        p.startswith(
            (
                "plugins/chatgpt-job-motivation",
                "plugins/chatgpt-job-pipeline/",
                "plugins/tests/",
            )
        )
        or p
        in {
            ".github/workflows/job-motivation.yml",
            "plugins/.agents/plugins/marketplace.json",
            "plugins/package_job_motivation.py",
            "plugins/requirements.txt",
            "resume-forme/job_pipeline/references/motivation-guide.md",
        }
        for p in paths
    ):
        workflows["job-motivation.yml"] = ["Web workflow, legacy regression and ZIP"]
    return workflows


def verify(pr, repo, task, base, spec, head, tests):
    contract = validate(repo, task, base, spec, head)
    pull = api(f"pulls/{pr}")
    if (pull["head"]["sha"], pull["base"]["sha"], pull["state"]) != (
        head,
        base,
        "open",
    ):
        raise Missing("current PR revisions differ")
    accepted = {head}
    merge = pull.get("merge_commit_sha")
    if valid_sha(merge):
        parents = [p["sha"] for p in api("git/commits/" + merge)["parents"]]
        if parents == [base, head]:
            accepted.add(merge)
    paths = diff_paths(repo, base, head)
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
                and p["base"]["sha"] == base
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
    branch = api("branches/" + pull["base"]["ref"])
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
    passing = (
        {
            node
            for run in current.get("runs", [])
            if run["sha"] == head
            for node, s in run["outcomes"].items()
            if s == "PASS"
        }
        if current.get("status") == "GREEN"
        else set()
    )
    result = decide(
        pr,
        head,
        base,
        spec,
        pull["user"]["login"],
        checks and trusted and known_contexts and current.get("status") == "GREEN",
        events,
        fixes,
        passing,
    )
    result.update(
        task_id=contract.manifest["task_id"],
        tests=tests,
        checks_ok=checks and known_contexts,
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
    if (fresh["head"]["sha"], fresh["base"]["sha"]) != (head, base):
        result["status"] = "NEEDS_VERIFICATION"
    return result
