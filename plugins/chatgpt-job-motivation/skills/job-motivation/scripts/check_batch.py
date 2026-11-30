"""Validate an in-session job ledger from stdin and print reconciled counts."""

import json
import sys
from collections import Counter


def text(value):
    return isinstance(value, str) and bool(value.strip())


def posting_key(row):
    if not text(row.get("posting")) or not text(row.get("role")):
        raise ValueError("target requires a posting identifier and role")
    return row["posting"].strip(), row["role"].strip()


def index_experiences(records):
    cache = {}
    for row in records:
        source = row.get("source")
        if not text(source) or row.get("kind") not in {"row", "page", "provided"}:
            raise ValueError("experience requires source and kind")
        if source in cache:
            raise ValueError(f"duplicate experience source: {source}")
        if not text(row.get("limits")):
            raise ValueError(f"experience limits missing: {source}")
        cache[source] = row
    return cache


def check_result(result, cache):
    status = result["status"]
    if status not in {"complete", "held", "failed"}:
        raise ValueError("unknown result status")
    for gate in ("job", "business", "experience"):
        evidence = result[gate]
        state = evidence["state"]
        if state not in {"verified", "partial", "missing", "conflict"}:
            raise ValueError(f"{gate}: unknown evidence state")
        if gate == "job":
            basis, image = evidence["basis"], evidence["image"]
            if basis not in {"text", "image"} or image not in {"none", "linked", "viewed", "read"}:
                raise ValueError("job: unknown basis or image stage")
            if state == "verified" and basis == "image" and image != "read":
                raise ValueError("job: verified image evidence requires reading the relevant text")
        if state != "verified":
            if status == "complete":
                raise ValueError(f"{gate}: unresolved evidence in completed result")
            continue
        if not text(evidence.get("source")) or not text(evidence.get("fact")):
            raise ValueError(f"{gate}: verification requires source and fact")
        if gate == "experience":
            row = cache.get(evidence["source"])
            if row is None or not text(row.get("action")):
                raise ValueError("experience: verified match requires a cached personal action")

    if status == "complete":
        if not text(result.get("company")) or not text(result.get("cover")):
            raise ValueError("complete result requires company and cover letter")
        resume = result.get("resume")
        if not isinstance(resume, list) or len(resume) not in (2, 3) or not all(map(text, resume)):
            raise ValueError("resume must contain two or three sentence entries")
    else:
        if not text(result.get("reason")):
            raise ValueError("held or failed result requires a reason")
        if result.get("cover") or result.get("resume"):
            raise ValueError("unfinished result must not include final drafts")


def reconcile(batch):
    urls = batch["urls"]
    if not isinstance(urls, list) or not urls or not all(map(text, urls)):
        raise ValueError("input URLs must be the original non-empty list")
    inputs = set()
    target_urls = {}
    occurrences = set()
    for target in sorted(batch["targets"], key=lambda item: item["input"]):
        number = target["input"]
        if type(number) is not int or not 1 <= number <= len(urls):
            raise ValueError("unknown input number")
        key = posting_key(target)
        if (number, key) in occurrences:
            raise ValueError("duplicate target within the same input")
        occurrences.add((number, key))
        inputs.add(number)
        seen_urls = target_urls.setdefault(key, set())
        url = urls[number - 1]
        if seen_urls and url not in seen_urls and not text(target.get("same_posting_source")):
            raise ValueError(f"duplicate across different URLs requires same_posting_source: {key}")
        seen_urls.add(url)
    if len(inputs) != len(urls):
        raise ValueError("missing input mapping")

    cache = index_experiences(batch["experiences"])
    counts = Counter()
    finished = set()
    for result in batch["results"]:
        key = posting_key(result)
        if key in finished:
            raise ValueError(f"duplicate result for target {key}")
        try:
            check_result(result, cache)
        except ValueError as exc:
            raise ValueError(f"{key}: {exc}") from exc
        finished.add(key)
        counts[result["status"]] += 1
    targets = target_urls.keys()
    if finished != targets:
        raise ValueError(f"target mismatch: missing {targets - finished}, unexpected {finished - targets}")

    kinds = Counter(row["kind"] for row in cache.values())
    return {
        "inputs": len(urls), "expanded": len(occurrences) - len(urls),
        "duplicates": len(occurrences) - len(targets), "complete": counts["complete"],
        "held": counts["held"], "failed": counts["failed"], "notion_rows_read": kinds["row"],
        "notion_pages_read": kinds["page"], "provided_sources": kinds["provided"],
    }


if __name__ == "__main__":
    try:
        print(json.dumps(reconcile(json.load(sys.stdin)), ensure_ascii=False))
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        sys.exit(f"batch: {exc}")
