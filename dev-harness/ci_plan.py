"""Executed only from the trusted base checkout, with a read-only GitHub token."""

import json
import re
import sys

from review_gate import api, flat_pages
from spec_validator import Missing, ancestor, contract_at, valid_sha


def plan(repo, pr, base, head, integration_base=None):
    pull = api(f"pulls/{pr}")
    if (pull["base"]["sha"], pull["head"]["sha"]) != (base, head):
        raise Missing("stale workflow")
    introduction = api("pulls/23").get("merged_at")
    if introduction and pull["created_at"] < introduction:
        return {"legacy": True}
    # The maintainer supplies the contract pin outside the candidate branch.
    # An independent review is still required before a merge recommendation.
    for comment in reversed(flat_pages(f"issues/{pr}/comments?per_page=100")):
        match = re.fullmatch(
            r"dh-spec-v1 ([A-Za-z0-9_-]+) ([a-f0-9]{40}) ([a-f0-9]{40})",
            comment["body"].strip(),
        )
        if match and comment["author_association"] == "OWNER":
            task, spec, tests = match.groups()
            approved_base = contract_at(repo, spec, task).manifest["base_sha"]
            ancestor(repo, approved_base, integration_base or base)
            ancestor(repo, approved_base, spec)
            ancestor(repo, spec, tests)
            ancestor(repo, tests, head)
            return dict(
                task=task, base=approved_base, spec=spec, tests=tests, head=head
            )
    raise Missing("missing repository owner contract pin")


if __name__ == "__main__":
    try:
        repo, pr, base, head, integration_base = sys.argv[1:]
        if not (valid_sha(base) and valid_sha(head) and int(pr) > 0):
            raise ValueError()
        print(json.dumps(plan(repo, int(pr), base, head, integration_base)))
    except (ValueError, Missing):
        sys.exit("NEEDS_VERIFICATION: current PR and owner contract pin required")
