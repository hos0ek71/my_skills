"""Validate immutable Git objects with the schema shipped with the trusted runner."""

import json
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCHEMA = json.loads((HERE / "templates/task.tests.schema.json").read_text())
ROOTS = {
    "harness_self": ("dev-harness/tests",),
    "workout": ("workout-mcp/tests",),
    "job_search_mcp": ("job-serch/mcp_server",),
    "job_search_harness": (
        "job-serch/harness/tests",
        "job-serch/new-job-list-csv/tests",
        "job-serch/rank-companies/tests",
    ),
    "job_pipeline": ("plugins/chatgpt-job-pipeline/skills/job-pipeline/tests",),
    "job_motivation": ("plugins/tests",),
    "launcher": ("job-serch/launcher_tests",),
    "security": ("security",),
    "documents": (),
}
SHA = re.compile(r"[a-f0-9]{40}")
STEM = re.compile(r"[A-Za-z0-9_-]+")
NODE = re.compile(r"(?:[\w-]+/)+test_[\w-]+\.py(?:::[A-Za-z_]\w*)+(?:\[[\w.,:+ -]+\])?")
MARKER = re.compile(r"[A-Za-z0-9_-]{1,80}")


def require(condition, message):
    if not condition:
        raise ValueError(message)


class Missing(Exception):
    """External evidence or a required local executable is unavailable."""


def git(repo, *args):
    p = subprocess.run(
        ["git", "--no-replace-objects", "-C", str(repo), *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=60,
    )
    if p.returncode:
        raise Missing("Git object or comparison unavailable")
    return p.stdout


def ancestor(repo, older, newer):
    require(valid_sha(older) and valid_sha(newer), "invalid commit SHA")
    for sha in {older, newer}:
        require(
            git(repo, "cat-file", "-t", sha).strip() == b"commit", "expected commit"
        )
    code = subprocess.run(
        [
            "git",
            "--no-replace-objects",
            "-C",
            str(repo),
            "merge-base",
            "--is-ancestor",
            older,
            newer,
        ],
        capture_output=True,
    ).returncode
    require(code == 0, "commit ancestry mismatch")


def valid_sha(value):
    return isinstance(value, str) and SHA.fullmatch(value) and value != "0" * 40


def blob(repo, sha, path):
    row = git(repo, "ls-tree", "-z", sha, "--", path)
    require(
        row.startswith((b"100644 blob ", b"100755 blob "))
        and row.split(b"\t", 1)[1] == path.encode() + b"\0",
        "missing or nonregular pinned file",
    )
    return git(repo, "cat-file", "blob", f"{sha}:{path}")


def decode(raw):
    def unique(pairs):
        obj = dict(pairs)
        require(len(obj) == len(pairs), "duplicate JSON key")
        return obj

    try:
        return json.loads(raw, object_pairs_hook=unique)
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("invalid JSON") from exc


def shape(value, rule):
    """Closed subset used by the repository's v1 JSON schema."""
    known = {
        "$schema",
        "title",
        "type",
        "additionalProperties",
        "properties",
        "required",
        "const",
        "pattern",
        "minItems",
        "minLength",
        "items",
        "enum",
        "uniqueItems",
    }
    require(not set(rule) - known, "unsupported policy schema")
    if "const" in rule:
        require(
            type(value) is type(rule["const"]) and value == rule["const"],
            "invalid constant",
        )
    if "enum" in rule:
        require(value in rule["enum"], "unrecognized value")
    kind = rule.get("type")
    if kind:
        kinds = {"object": dict, "array": list, "string": str, "boolean": bool}
        require(type(value) is kinds[kind], "incorrect field type")
    if kind == "object":
        require(
            set(rule["required"]) <= value.keys() <= rule["properties"].keys(),
            "unknown or missing field",
        )
        for key, item in value.items():
            shape(item, rule["properties"][key])
    elif kind == "array":
        require(len(value) >= rule.get("minItems", 0), "empty list")
        if rule.get("uniqueItems"):
            require(
                len(set(map(json.dumps, value))) == len(value), "duplicate list item"
            )
        for item in value:
            shape(item, rule["items"])
    elif kind == "string":
        require(len(value.strip()) >= rule.get("minLength", 0), "blank string")
        if "pattern" in rule:
            require(re.fullmatch(rule["pattern"], value), "invalid field format")


def check_manifest(data):
    shape(data, SCHEMA)
    require(
        valid_sha(data["base_sha"]) and not data["task_id"].startswith("EXAMPLE"),
        "example or invalid baseline",
    )
    ac = {r["id"] for r in data["requirements"]}
    cases = data["test_cases"]
    require(
        len(ac) == len(data["requirements"])
        and len({c["id"] for c in cases}) == len(cases),
        "duplicate requirement or case",
    )
    active = {
        k for k, v in data["categories"].items() if v["applicability"] == "applicable"
    }
    for c in cases:
        require(
            set(c["requirements"]) <= ac and set(c["categories"]) <= active,
            "unknown or inapplicable reference",
        )
    required = [c for c in cases if c["required"]]
    for key, expected in [("requirements", ac), ("categories", active)]:
        require(
            {x for c in required for x in c[key]} == expected,
            "missing required coverage",
        )


def node_ok(node, profile):
    return (
        isinstance(node, str)
        and NODE.fullmatch(node)
        and any(node.startswith(root + "/") for root in ROOTS[profile])
    )


def check_bindings(data, mapping):
    require(
        isinstance(mapping, dict)
        and set(mapping) == {"cases", "replacements"}
        and isinstance(mapping["cases"], dict)
        and isinstance(mapping["replacements"], dict),
        "invalid binding map",
    )
    required = {c["id"] for c in data["test_cases"] if c["required"]}
    require(
        required <= mapping["cases"].keys() <= {c["id"] for c in data["test_cases"]},
        "missing or unknown case bindings",
    )
    for rows in mapping["cases"].values():
        require(isinstance(rows, list) and rows, "empty case binding")
        seen = set()
        for row in rows:
            require(
                isinstance(row, dict) and set(row) == {"profile", "node", "assertion"},
                "invalid binding fields",
            )
            profile, node, marker = row["profile"], row["node"], row["assertion"]
            require(
                profile in data["regression_suites"] and node_ok(node, profile),
                "invalid bound profile or node",
            )
            require(
                node not in seen
                and isinstance(marker, str)
                and (not marker or MARKER.fullmatch(marker)),
                "invalid assertion or duplicate node",
            )
            seen.add(node)
    for old, item in mapping["replacements"].items():
        require(
            isinstance(item, dict)
            and set(item) == {"node", "reason"}
            and isinstance(item["reason"], str)
            and item["reason"].strip()
            and any(
                node_ok(old, p) and node_ok(item["node"], p)
                for p in data["regression_suites"]
            )
            and old != item["node"],
            "invalid regression replacement",
        )
        require(
            any(
                r["node"] == item["node"]
                for tc in required
                for r in mapping["cases"][tc]
            ),
            "replacement needs required binding",
        )


@dataclass
class Contract:
    manifest: dict
    mapping: dict


def contract_at(repo, sha, task):
    require(isinstance(task, str) and STEM.fullmatch(task), "invalid task stem")
    prefix = "docs/tasks/" + task
    manifest = decode(blob(repo, sha, prefix + ".tests.json"))
    check_manifest(manifest)
    require(manifest["spec_path"] == prefix + ".md", "mismatched task path")
    mapping = decode(blob(repo, sha, prefix + ".bindings.json"))
    check_bindings(manifest, mapping)
    return Contract(manifest, mapping)


def manifests(repo, sha):
    return [
        p
        for p in git(
            repo, "ls-tree", "-r", "--name-only", "-z", sha, "--", "docs/tasks"
        )
        .decode()
        .split("\0")
        if re.fullmatch(r"docs/tasks/[\w-]+\.tests\.json", p)
    ]


def validate(repo, task, base, spec, head):
    ancestor(repo, base, spec)
    ancestor(repo, spec, head)
    result = contract_at(repo, spec, task)
    prefix = "docs/tasks/" + task
    for suffix in [".md", ".tests.json", ".bindings.json"]:
        require(
            blob(repo, head, prefix + suffix) == blob(repo, spec, prefix + suffix),
            "approved bytes changed",
        )
    require(result.manifest["base_sha"] == base, "baseline mismatch")
    for path in manifests(repo, head):
        if path != prefix + ".tests.json":
            other = decode(blob(repo, head, path))
            require(
                isinstance(other, dict)
                and other.get("task_id") != result.manifest["task_id"],
                "duplicate task ID",
            )
    return result
