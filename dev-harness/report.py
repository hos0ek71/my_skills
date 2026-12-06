"""Present the gate's verdict. Raw process output is never a report field."""

import json

FIELDS = (
    "status",
    "task",
    "task_id",
    "pr",
    "base",
    "spec",
    "tests",
    "head",
    "reason",
    "requirements",
    "mapping",
    "test_files",
    "cases",
    "runs",
    "missing",
    "documents",
    "security",
    "ci_artifact",
    "integration_base",
    "checkout_sha",
    "checks_ok",
    "execution_status",
    "findings",
    "independent_approval",
    "bootstrap_or_changed_workflow",
    "branch_protected",
    "actions",
)


def render(result, fmt="json"):
    public = {key: result[key] for key in FIELDS if key in result}
    if fmt == "json":
        return json.dumps(public, ensure_ascii=False, indent=2)
    if fmt != "markdown":
        raise ValueError("unknown report format")
    lines = ["# Development Harness 검증", "", "**" + public["status"] + "**", ""]
    for key in ("task_id", "pr", "base", "spec", "tests", "head", "reason"):
        if key in public:
            lines.append(f"- {key} `{public[key]}`")
    lines += ["", "| AC | TC | 실제 테스트 | 기준 | 최종 |", "|---|---|---|---|---|"]
    for case, items in public.get("cases", {}).items():
        for item in items:
            ac = ", ".join(public.get("mapping", {}).get(case, []))
            lines.append(
                f"| {ac} | {case} | `{item['node']}` | {item['red']} | {item.get('green', '—')} |"
            )
    for key in (
        "requirements",
        "test_files",
        "runs",
        "missing",
        "documents",
        "security",
        "ci_artifact",
        "integration_base",
        "checkout_sha",
        "checks_ok",
        "execution_status",
        "findings",
        "independent_approval",
        "bootstrap_or_changed_workflow",
        "branch_protected",
        "actions",
    ):
        if key in public:
            lines += [
                "",
                f"## {key}",
                "",
                "```json",
                json.dumps(public[key], ensure_ascii=False, indent=2),
                "```",
            ]
    return "\n".join(lines)
