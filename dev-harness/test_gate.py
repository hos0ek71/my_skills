"""Replay test-only, baseline and candidate revisions using fixed local suites."""

import contextlib
import ctypes
import json
import os
from pathlib import Path
import platform
import re
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
import uuid
import xml.etree.ElementTree as ET

from spec_validator import (
    HERE,
    ROOTS,
    Missing,
    ancestor,
    blob,
    contract_at,
    git,
    manifests,
    require,
    validate,
)


def workout_environment(dsn):
    require(
        isinstance(dsn, str)
        and re.fullmatch(
            r"postgresql://postgres@127\.0\.0\.1:([1-9][0-9]{0,4})/postgres", dsn
        ),
        "dedicated loopback PostgreSQL is required",
    )
    require(int(dsn.split(":")[-1].split("/")[0]) <= 65535, "invalid port")
    return {"WORKOUT_TEST_POSTGRES_DSN": dsn}


def classify_run(events, code, timeout):
    if timeout:
        return "TIMEOUT"
    if (
        not isinstance(events, dict)
        or not events.get("nodes")
        or events.get("invalid", True)
    ):
        return "INCOMPLETE"
    if code != 0:
        return "FAIL"
    return "PASS"


def snapshots(repo, sha, dest):
    dest.mkdir()
    # Only tracked files enter the fresh checkout, including for a local dirty tree.
    with tempfile.TemporaryFile() as archive:
        proc = subprocess.run(
            [
                "git",
                "--no-replace-objects",
                "-C",
                str(repo),
                "archive",
                "--format=tar",
                sha,
            ],
            stdout=archive,
            stderr=subprocess.DEVNULL,
            timeout=120,
        )
        if proc.returncode:
            raise Missing("snapshot unavailable")
        archive.seek(0)
        with tarfile.open(fileobj=archive) as tree:
            for item in tree:
                require(item.isfile() or item.isdir(), "nonregular snapshot member")
                tree.extract(item, dest, filter="data")


def sandbox(args, scratch, db):
    if sys.platform == "darwin":
        # Child harness integration tests inherit the outer kernel policy.
        lib = ctypes.CDLL("/usr/lib/libsandbox.1.dylib")
        lib.sandbox_check.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int]
        if (
            os.environ.get("DH_NESTED") == "1"
            and lib.sandbox_check(os.getpid(), None, 0) == 1
        ):
            # Both the parent process and the nested fixture already run inside the OS sandbox.
            return args
        readable = [
            "/System",
            "/usr",
            "/bin",
            "/sbin",
            "/Library/Developer/CommandLineTools",
            "/opt/homebrew/Cellar",
            "/opt/homebrew/opt",
            "/private/etc",
            "/dev",
            sys.prefix,
            sys.base_prefix,
        ]
        rule = " ".join(
            "(subpath " + json.dumps(str(Path(p).resolve())) + ")" for p in readable
        )
        policy = (
            '(version 1)(deny default)(import "system.sb")(allow process* sysctl-read mach-lookup ipc-posix* '
            "file-read-metadata system-socket)(allow signal (target same-sandbox))(allow file-read* "
            + rule
            + ")"
            "(allow file-read* file-write* (subpath "
            + json.dumps(str(scratch.resolve()))
            + "))"
            '(allow file-write* (literal "/dev/null"))'
        )
        if db:
            policy += (
                '(allow network-outbound (remote tcp "localhost:'
                + db.split(":")[-1].split("/")[0]
                + '"))'
            )
            policy += '(allow network* (local ip "localhost:*"))'
        return ["/usr/bin/sandbox-exec", "-p", policy, *args]
    if sys.platform.startswith("linux"):
        interfaces = {p.name for p in Path("/sys/class/net").iterdir()}
        if interfaces == {"lo"} and Path("/.dockerenv").is_file():
            return args
    raise Missing("use the disposable offline container described in the README")


def invoke(args, cwd, env, timeout):
    with subprocess.Popen(
        args,
        cwd=cwd,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    ) as proc:
        try:
            return proc.wait(timeout=timeout), False
        except subprocess.TimeoutExpired:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
            return proc.returncode, True


def safe_node(node):
    # Legacy parameter IDs can contain free text. Keep only readable Python IDs and
    # simple public parameter labels; preserve exact comparisons internally.
    import hashlib

    if (
        re.fullmatch(r"[\w./-]+(?:::[\w-]+)+(?:\[[\w.-]+\])?", node)
        and len(node) <= 220
    ):
        return node
    return "node-" + hashlib.sha256(node.encode()).hexdigest()[:20]


def observe(repo, sha, profile, directory, markers, *, selectors=None, collect=False):
    rid = uuid.uuid4().hex
    record = dict(
        id=rid,
        sha=sha,
        profile=profile,
        python=platform.python_version(),
        platform=sys.platform,
        collection=collect,
    )
    with tempfile.TemporaryDirectory(prefix="dh-run-") as temp:
        scratch = Path(temp).resolve()
        source = scratch / "source"
        snapshots(repo, sha, source)
        work = source / "workout-mcp" if profile == "workout" else source
        for sub in ["home", "tmp"]:
            (scratch / sub).mkdir()
        env = {
            "HOME": str(scratch / "home"),
            "TMPDIR": str(scratch / "tmp"),
            "PATH": "/Library/Developer/CommandLineTools/usr/bin:" + os.defpath
            if sys.platform == "darwin"
            else os.defpath,
            "LANG": "en_US.UTF-8" if sys.platform == "darwin" else "C.UTF-8",
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            "DH_NESTED": "1",
        }
        dsn = None
        if profile == "workout":
            dsn = os.environ.get("WORKOUT_TEST_POSTGRES_DSN")
            env.update(workout_environment(dsn))
            # Chromium is preinstalled in the disposable execution image.
            env["PLAYWRIGHT_BROWSERS_PATH"] = "/ms-playwright"
        if profile == "job_search_harness":
            env["JOB_SKILLS_DIR"] = str(source / "job-serch")
        if profile == "job_search_mcp":
            env.update(
                JOB_SEARCH_DATA=str(scratch / "tmp/data"),
                JOB_SEARCH_CONFIG_FILE=str(scratch / "tmp/empty.json"),
            )
        observer = scratch / "observer.py"
        shutil.copyfile(HERE / "pytest_observer.py", observer)
        xml = scratch / "current.xml"
        argv = [
            "--rootdir",
            str(source),
            "-q",
            "--tb=no",
            "--junitxml",
            str(xml),
            "-p",
            "no:cacheprovider",
        ]
        if collect:
            argv += ["--collect-only"]
        # Resolve selectors as argv entries; no expression, glob, or shell execution.
        argv += (
            [
                str(source / s.split("::", 1)[0]) + "::" + s.split("::", 1)[1]
                for s in selectors
            ]
            if selectors
            else [str(source / directory)]
        )
        output = scratch / "result.json"
        config = scratch / "request.json"
        config.write_text(
            json.dumps(
                dict(root=str(source), markers=markers, argv=argv, out=str(output))
            )
        )
        code, timed = invoke(
            sandbox([sys.executable, "-I", str(observer), str(config)], scratch, dsn),
            work,
            env,
            900 if profile == "workout" else 300,
        )
        events = {}
        xml_count = None
        xml_nodes = {}
        if not timed and output.is_file() and xml.is_file():
            try:
                events = json.loads(output.read_bytes())
                cases = ET.parse(xml).findall(".//testcase")
                xml_count = len(cases)
                for case in cases:
                    prop = case.find("./properties/property[@name='dh_node']")
                    if prop is not None:
                        outcomes = {
                            tag
                            for tag in ("skipped", "error", "failure")
                            if case.find(tag) is not None
                        }
                        xml_nodes.setdefault(prop.get("value"), set()).update(outcomes)
            except (ValueError, ET.ParseError):
                events = {}
        status = classify_run(events, code, timed)
        nodes = events.get("nodes", [])
        phases = events.get("phases", {})
        if not collect and (
            xml_count is None
            or xml_count < len(nodes)
            or set(phases) != set(nodes)
            or set(xml_nodes) != set(nodes)
            or len(nodes) != len(set(nodes))
        ):
            status = "INCOMPLETE" if not timed else "TIMEOUT"
        results = {}
        for node in nodes:
            phase = phases.get(node, {})
            if phase.get("setup") == "passed" and phase.get("teardown") == "passed":
                results[node] = {"passed": "PASS", "expected_assertion": "RED"}.get(
                    phase.get("call"), str(phase.get("call", "missing")).upper()
                )
            else:
                results[node] = (
                    str(phase.get("setup", "missing")).upper()
                    if phase.get("setup") != "passed"
                    else "ERROR"
                )
        if not collect and any(
            xml_nodes.get(n) for n, v in results.items() if v == "PASS"
        ):
            status = "FAIL"
        record.update(
            exit_code=code,
            status=status,
            collected=[safe_node(n) for n in nodes],
            outcomes={safe_node(k): v for k, v in results.items()}
            if not collect
            else {},
            matched_assertions={
                safe_node(n): marker
                for n, marker in events.get("matched", {}).items()
                if marker in markers.get(n, ())
            },
            junit_cases=xml_count,
        )
        return record, results


def diff_paths(repo, older, newer):
    return (
        git(repo, "diff", "--no-renames", "--name-only", "-z", older, newer)
        .decode()
        .split("\0")[:-1]
    )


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


def affected_profiles(paths):
    # The two unconditional workflows run on every PR. Only their changed
    # components become task profiles; selective workflows imply all their suites.
    suites = {
        "job-search-mcp-test.yml": {"job_search_mcp", "job_search_harness", "launcher"},
        "job-serch-harness.yml": {"job_search_harness"},
        "job-motivation.yml": {"job_motivation", "job_pipeline"},
    }
    affected = set()
    for workflow in required_workflows(paths):
        affected.update(suites.get(workflow, ()))
    prefixes = {
        "workout": ("workout-mcp/",),
        "job_pipeline": ("resume-forme/job_pipeline/",),
        "security": (
            "security/",
            "scripts/security-check.sh",
            ".github/workflows/security.yml",
        ),
        "harness_self": ("dev-harness/", ".github/workflows/dev-gate.yml"),
    }
    affected.update(
        profile
        for profile, roots in prefixes.items()
        if any(p.startswith(roots) for p in paths)
    )
    if ".github/workflows/security.yml" in paths:
        affected.update({"workout", "job_search_mcp"})
    return affected


def replacement_targets(groups):
    edges = {}
    for group in groups:
        for old, item in group.items():
            target = item["node"]
            require(
                edges.setdefault(old, target) == target,
                "conflicting approved replacements",
            )
    terminals = {}
    for old in edges:
        path = set()
        node = old
        while node in edges and node not in terminals:
            require(node not in path, "cyclic approved replacements")
            path.add(node)
            node = edges[node]
        terminal = terminals.get(node, node)
        terminals.update(dict.fromkeys(path, terminal))
    return terminals


def verify(command, repo, task, base, spec, head, tests):
    state = dict(
        task=task,
        base=base,
        spec=spec,
        head=head,
        tests=tests,
        runs=[],
        cases={},
        missing=[],
        security="verify in Repository security workflow",
    )
    try:
        contract = validate(repo, task, base, spec, head)
        ancestor(repo, spec, tests)
        ancestor(repo, tests, head)
        require(
            git(repo, "rev-list", "--parents", "-n", "1", tests).decode().split()
            == [tests, spec],
            "expected a single tests-only commit on spec",
        )
        profiles = contract.manifest["regression_suites"]
        require(
            affected_profiles(diff_paths(repo, base, head)) <= set(profiles),
            "affected profile omitted",
        )
        directories = [d for p in profiles for d in ROOTS[p]]
        changed = diff_paths(repo, spec, tests)
        require(
            changed
            and all(
                any(path.startswith(d + "/") for d in directories)
                and (
                    "/tests/" in path
                    or "/launcher_tests/" in path
                    or Path(path).name.startswith("test_")
                )
                for path in changed
            ),
            "test commit includes non-test changes",
        )
        require(
            not set(changed) & set(diff_paths(repo, tests, head)),
            "test-only sources changed after RED",
        )
        for path in diff_paths(repo, base, spec):
            require(
                (
                    path.startswith(("docs/", "dev-harness/templates/"))
                    and path.endswith((".md", ".json"))
                )
                or path
                in {
                    "AGENTS.md",
                    "README.md",
                    "BACKLOG.md",
                    ".github/pull_request_template.md",
                    "dev-harness/README.md",
                },
                "baseline includes non-contract changes",
            )
        state.update(
            task_id=contract.manifest["task_id"],
            requirements=contract.manifest["requirements"],
            mapping={
                c["id"]: c["requirements"] for c in contract.manifest["test_cases"]
            },
            test_files=sorted(
                set(changed)
                | {
                    p
                    for p in diff_paths(repo, tests, head)
                    if any(p.startswith(d + "/") for d in directories)
                    and Path(p).name.startswith("test_")
                }
            ),
        )
        required = {c["id"] for c in contract.manifest["test_cases"] if c["required"]}
        rows = {
            tc: [dict(row) for row in group]
            for tc, group in contract.mapping["cases"].items()
            if tc in required
        }
        all_rows = [r for group in rows.values() for r in group]
        markers = {}
        for r in all_rows:
            blob(repo, tests, r["node"].split("::")[0])
            require(
                blob(repo, tests, r["node"].split("::")[0])
                == blob(repo, head, r["node"].split("::")[0]),
                "mapped test source changed",
            )
            markers.setdefault(r["node"], []).append(r["assertion"])
        red_results = {}
        matched = {}
        invalid_red = False
        for profile in profiles:
            for directory in ROOTS[profile]:
                selected = sorted(
                    {
                        r["node"]
                        for r in all_rows
                        if r["profile"] == profile
                        and r["node"].startswith(directory + "/")
                    }
                )
                if not selected:
                    continue
                family = sorted({n.split("[", 1)[0] for n in selected})
                run, results = observe(
                    repo, tests, profile, directory, markers, selectors=family
                )
                if set(results) != set(selected):
                    invalid_red = True
                state["runs"].append(run)
                if run["status"] not in {"PASS", "FAIL"} or run["exit_code"] not in (
                    0,
                    1,
                ):
                    invalid_red = True
                red_results.update(results)
                matched.update(run["matched_assertions"])
        expectations = {
            c["id"]: c["red_expectation"] for c in contract.manifest["test_cases"]
        }
        for tc, group in rows.items():
            entries = []
            for row in group:
                node = row["node"]
                observed = red_results.get(node)
                verdict = {"PASS": "BASELINE_PASS", "RED": "RED"}.get(
                    observed, "INVALID_RED"
                )
                if (
                    observed == "RED"
                    and matched.get(safe_node(node)) != row["assertion"]
                ):
                    verdict = "INVALID_RED"
                if expectations[tc] == "new_behavior" and observed != "RED":
                    verdict = "INVALID_RED"
                if expectations[tc] == "baseline_protection" and observed != "PASS":
                    verdict = "INVALID_RED"
                entries.append(dict(node=node, red=verdict, assertion=row["assertion"]))
            state["cases"][tc] = entries
        red_states = {r["red"] for group in state["cases"].values() for r in group}
        if invalid_red or "INVALID_RED" in red_states:
            return dict(state, status="INVALID_RED")
        if command == "verify-red":
            return dict(state, status="RED" if "RED" in red_states else "BASELINE_PASS")
        require(command == "verify-green", "unknown test command")
        retained = set()
        active_cases = {}
        prior_paths = set(manifests(repo, base))
        historical = {
            p: contract_at(repo, base, Path(p).name.removesuffix(".tests.json"))
            for p in prior_paths
        }
        replacement = replacement_targets(
            [h.mapping["replacements"] for h in historical.values()]
            + [contract.mapping["replacements"]]
        )
        head_paths = set(manifests(repo, head))
        for path, prior in historical.items():
            if prior.mapping["replacements"]:
                require(path in head_paths, "approved replacement history removed")
        for path in head_paths:
            current_contract = contract_at(
                repo, head, Path(path).name.removesuffix(".tests.json")
            )
            prior_edges = (
                historical[path].mapping["replacements"] if path in historical else {}
            )
            current_edges = current_contract.mapping["replacements"]
            require(
                all(current_edges.get(n) == entry for n, entry in prior_edges.items()),
                "approved replacement history changed",
            )
            if current_contract.manifest["task_id"] != contract.manifest["task_id"]:
                require(
                    current_edges == prior_edges, "unapproved replacement declaration"
                )
            for case in current_contract.manifest["test_cases"]:
                if case["required"]:
                    active_cases[(current_contract.manifest["task_id"], case["id"])] = {
                        row["node"]
                        for row in current_contract.mapping["cases"][case["id"]]
                    }
        for historic in historical.values():
            for c in historic.manifest["test_cases"]:
                if c["required"]:
                    for row in historic.mapping["cases"][c["id"]]:
                        node = row["node"]
                        active = active_cases.get(
                            (historic.manifest["task_id"], c["id"]), set()
                        )
                        require(
                            node in active or node in replacement,
                            "prior mandatory binding removed without approved replacement",
                        )
                        if row["profile"] in profiles:
                            retained.add(node)
        passed = set()
        good = True
        if "documents" in profiles:
            git(repo, "diff", "--check", base, head)
            state["documents"] = "PASS"
        for profile in profiles:
            for directory in ROOTS[profile]:
                # Security scanners/compatibility jobs also run in the existing CI.
                existing = (
                    git(repo, "ls-tree", "-r", "--name-only", base, "--", directory)
                    .decode()
                    .splitlines()
                )
                if any(
                    Path(p).name.startswith("test_") and p.endswith(".py")
                    for p in existing
                ):
                    run, old = observe(repo, base, profile, directory, {}, collect=True)
                    state["runs"].append(run)
                    good &= run["status"] == "PASS"
                    retained.update(old)
                run, results = observe(repo, head, profile, directory, {})
                state["runs"].append(run)
                passed.update(node for node, v in results.items() if v == "PASS")
                good &= (
                    run["status"] == "PASS"
                    and bool(results)
                    and all(v == "PASS" for v in results.values())
                )
        missing = {n for n in retained - passed if replacement.get(n) not in passed}
        state["missing"] = sorted(safe_node(n) for n in missing)
        for group in state["cases"].values():
            for entry in group:
                entry["green"] = (
                    "PASS" if entry["node"] in passed else "MISSING_OR_FAILED"
                )
                good &= entry["green"] == "PASS"
        return dict(state, status="GREEN" if good and not missing else "FAIL")
    except ValueError as exc:
        return dict(state, status="FAIL", reason=str(exc))
    except (Missing, OSError, subprocess.TimeoutExpired):
        return dict(
            state,
            status="NEEDS_VERIFICATION",
            reason="required isolated execution evidence unavailable",
        )
