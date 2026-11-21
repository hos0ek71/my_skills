#!/usr/bin/env python3
"""Fail-closed, local-only T0–T6 stage and artifact ledger (stdlib)."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import zipfile

REQUIRED = {
    "T0": [],
    "T1": ["01_회사조사.md", ".pipeline/keywords.txt"],
    "T2": ["02_근거팩.md"],
    "T3": ["03_소재배분.md", "03_지원동기수정안.md"],
    "T4": ["04_자기소개서.md", "04_이력서지원동기.md", "04_자소서리포트.md"],
    "T5": ["05_팩트체크.md"],
    "T6": ["06_서류점검.md", ".last-review.md", "00_파이프라인_요약.md"],
}
DEPS = {"T0": [], "T1": ["T0"], "T2": ["T0"], "T3": ["T1", "T2"], "T4": ["T3"], "T5": ["T4"], "T6": ["T5"]}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def contained(root: Path, relative: str) -> Path:
    if not relative or Path(relative).is_absolute() or ".." in Path(relative).parts:
        raise ValueError("Unsafe output path")
    path = (root / relative).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError("Output path escapes run directory")
    return path


def save(root: Path, state: dict) -> None:
    target = root / ".pipeline" / "state.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf8", dir=target.parent, delete=False) as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())
        name = f.name
    os.replace(name, target)


def load(root: Path) -> dict:
    return json.loads((root / ".pipeline" / "state.json").read_text(encoding="utf8"))


def init(root: Path, posting_url: str, resume: Path, cover: Path, test_only: bool = False) -> dict:
    if not re.match(r"^https://", posting_url):
        raise ValueError("A HTTPS public job-posting URL is required")
    if not resume.is_file() or not cover.is_file():
        raise ValueError("Source resume and cover-letter DOCX files must exist")
    if resume.resolve() == cover.resolve():
        raise ValueError("This portable runner expects separate resume and cover-letter sources; for embedded cover letter, first extract a safe copy")
    for file in (resume, cover):
        with zipfile.ZipFile(file) as z:
            if z.testzip() is not None or "word/document.xml" not in z.namelist():
                raise ValueError(f"Invalid DOCX {file.name}")
    if (root / ".pipeline" / "state.json").exists():
        raise FileExistsError("State exists. Resume rather than overwrite the run.")
    root.mkdir(parents=True, exist_ok=True)
    sources = {"resume": {"path": str(resume.resolve()), "sha256": sha256(resume)},
               "cover": {"path": str(cover.resolve()), "sha256": sha256(cover)}}
    state = {"schema_version": 1, "posting_url": posting_url, "test_only": test_only, "sources": sources,
             "stages": {x: {"status": "pending"} for x in REQUIRED}}
    save(root, state)
    return state


def validate(root: Path, state: dict, stage: str, evidence: dict) -> None:
    if stage not in REQUIRED:
        raise ValueError("Unknown stage")
    if state["stages"][stage]["status"] == "passed":
        raise ValueError(f"{stage} already passed; immutable pass record")
    for dep in DEPS[stage]:
        if state["stages"][dep]["status"] != "passed":
            raise ValueError(f"Dependency blocked: {dep}")
    if stage == "T0":
        if not all(sha256(Path(v["path"])) == v["sha256"] for v in state["sources"].values()):
            raise ValueError("Original documents changed")
        return
    if stage == "T6":
        company = evidence.get("company")
        if not isinstance(company, str) or not company.strip() or "/" in company or "\\" in company:
            raise ValueError("T6 requires a safe company value")
        names = [f"이력서({company}).docx", f"자기소개서({company}).docx", f"면접예상질문-{company}.md"]
    else:
        names = []
    for relative in REQUIRED[stage] + names:
        p = contained(root, relative)
        if not p.is_file() or p.stat().st_size == 0:
            raise ValueError(f"Missing/empty stage artifact: {relative}")
    if stage == "T1":
        facts = evidence.get("company_facts", [])
        if len(facts) < 2 or any(not isinstance(f, dict) or not f.get("url", "").startswith("https://") or not f.get("checked_date") or not f.get("fact") for f in facts):
            raise ValueError("T1 requires 2 sourced dated company facts")
    if stage == "T2":
        for k in ("experience_read", "experience_total", "context_read", "context_total"):
            if not isinstance(evidence.get(k), int) or isinstance(evidence[k], bool):
                raise ValueError(f"T2 count missing: {k}")
        if evidence["experience_read"] != evidence["experience_total"] or evidence["context_read"] != evidence["context_total"] or evidence["experience_total"] <= 0 or evidence["context_total"] <= 0:
            raise ValueError("T2 must fully read nonempty Notion sources")
        if not evidence.get("actual_notion_read") and not (state.get("test_only") and evidence.get("synthetic_data")):
            raise ValueError("T2 requires a real Notion read (synthetic allowed only for test_only runs)")
    if stage == "T3" and (evidence.get("unique_primary_experiences") != 4 or not evidence.get("claims_evidenced")):
        raise ValueError("T3 must map 4 unique sourced experiences")
    if stage == "T4" and (not evidence.get("original_facts_preserved") or not evidence.get("no_shorten") or not evidence.get("resume_motivation_2to3")):
        raise ValueError("T4 invariant not attested")
    if stage == "T5":
        if evidence.get("blockers") != 0 or not evidence.get("claims_checked") or evidence.get("review_mode") not in (("same_session", "api_independent", "offline_fixture") if state.get("test_only") else ("same_session", "api_independent")):
            raise ValueError("T5 needs evidence review and zero blockers")
    if stage == "T6":
        if not all(evidence.get(k) is True for k in ("xml_checked", "all_pages_visually_reviewed", "original_facts_preserved")):
            raise ValueError("T6 missing XML, all-page visual or factual check")
        for rel in names[:2]:
            with zipfile.ZipFile(contained(root, rel)) as z:
                if z.testzip() is not None or "word/document.xml" not in z.namelist():
                    raise ValueError(f"Invalid DOCX {rel}")
    for item in state["sources"].values():
        if sha256(Path(item["path"])) != item["sha256"]:
            raise ValueError("Original source file hash changed")


def mark(root: Path, stage: str, evidence: dict) -> None:
    state = load(root)
    validate(root, state, stage, evidence)
    state["stages"][stage] = {"status": "passed", "evidence": evidence}
    save(root, state)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    subs = p.add_subparsers(dest="cmd", required=True)
    a = subs.add_parser("init")
    for name in ("dir", "posting_url", "resume", "cover"):
        a.add_argument("--" + name.replace("_", "-"), required=True)
    a.add_argument("--test-only", action="store_true", help="Synthetic fixture: cannot certify real Notion or independent review")
    b = subs.add_parser("mark")
    b.add_argument("--dir", required=True)
    b.add_argument("--stage", required=True, choices=list(REQUIRED))
    b.add_argument("--evidence", default="{}", help="JSON object of verified stage facts")
    c = subs.add_parser("status")
    c.add_argument("--dir", required=True)
    args = p.parse_args()
    try:
        root = Path(args.dir).resolve()
        if args.cmd == "init":
            state = init(root, args.posting_url, Path(args.resume), Path(args.cover), args.test_only)
        elif args.cmd == "mark":
            evidence = json.loads(args.evidence)
            if not isinstance(evidence, dict):
                raise ValueError("--evidence must be a JSON object")
            mark(root, args.stage, evidence)
            state = load(root)
        else:
            state = load(root)
        print(json.dumps({"stages": {k: v["status"] for k, v in state["stages"].items()}, "posting_url": state["posting_url"], "test_only": state.get("test_only", False)}, ensure_ascii=False))
    except (ValueError, FileNotFoundError, FileExistsError, zipfile.BadZipFile, json.JSONDecodeError) as ex:
        print(f"BLOCKED: {ex}", file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
