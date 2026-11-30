#!/usr/bin/env python3
"""Fail-closed execution harness for the existing job-serch scripts.

Start runs build.py (which invokes extract.py), collect_postings.py and
pack_batches.py. Finalize requires a complete, reviewed 판정.json before
running build_outputs.py. This script does NOT invent Notion or job evidence.
"""
from __future__ import annotations

import argparse
import csv
from datetime import date, datetime, timezone
import hashlib
import json
import os
import tempfile
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "new-job-list-csv" / "scripts" / "build.py"
EXTRACT = ROOT / "html-job-list-to-csv" / "scripts" / "extract.py"
RANK = ROOT / "rank-companies" / "scripts"
COLLECT = RANK / "collect_postings.py"
PACK = RANK / "pack_batches.py"
OUTPUT = RANK / "build_outputs.py"
SCRIPTS = (BUILD, EXTRACT, COLLECT, PACK, OUTPUT, RANK / "score.py", RANK / "safe_http.py",
           RANK / "collection_store.py", RANK / "collection_profile.py", Path(__file__))
COLUMNS = ("번호", "페이지", "기업명", "공고명", "근무지역", "경력",
           "학력", "고용형태", "직무태그", "마감표시", "공고ID", "공고URL")
KNOWN = {"ok", "mixed", "image", "empty", "blocked", "expired",
         "invalid_input", "fetch_failed"}
REVIEWABLE = {"ok", "mixed"}
COLLECT_CACHE = ("postings.jsonl", "companies.jsonl", "blocked_hosts.json", "summary.json")


class GateError(Exception):
    """A prerequisite or execution gate failed."""


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def save_json(path, data, *, durable=False):
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("w", encoding="utf-8") as handle:
        handle.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
        if durable:
            handle.flush()
            os.fsync(handle.fileno())
    tmp.replace(path)
    if durable:
        sync_dir(path.parent)


def sync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def records(path):
    with Path(path).open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        return reader.fieldnames or [], list(reader)


def artifact_hashes(paths):
    return {str(path.resolve()): digest(path) for path in paths}


def verify_hashes(saved, label):
    for name, expected in saved.items():
        path = Path(name)
        if path.is_symlink() or not path.is_file() or digest(path) != expected:
            raise GateError(f"{label}: 파일이 없거나 검증 후 수정됨: {name}")


def check_scope(scope, applied_count):
    parts = [p.strip() for p in scope.split("·")]
    if not parts or any(not re.fullmatch(r".+\s\d+/\d+", p) for p in parts):
        raise GateError("Notion 조회 범위는 '지원목록 45/45 · 취업 기준 15/15 · 프로젝트 4/4' 형식이어야 합니다")
    if not all(int(p.rsplit(" ", 1)[1].split("/")[0]) <= int(p.rsplit(" ", 1)[1].split("/")[1]) for p in parts):
        raise GateError("Notion 조회 수가 대상 수보다 큽니다")
    match = next((re.search(r"^지원목록\s+(\d+)/(\d+)$", p) for p in parts
                  if p.startswith("지원목록 ")), None)
    if not match or int(match[1]) != applied_count or int(match[2]) != applied_count:
        raise GateError("지원목록 조회 건수와 applied JSON 회사 수가 일치해야 합니다")
    for label in ("취업 기준", "프로젝트"):
        matches = [re.fullmatch(rf"{label} (\d+)/(\d+)", p) for p in parts if p.startswith(label + " ")]
        if len(matches) != 1 or not matches[0] or not 0 < int(matches[0][1]) == int(matches[0][2]):
            raise GateError(f"{label}: 필요한 Notion 범위를 모두 조회해야 합니다")
    return " · ".join(parts)


def applied_count(path):
    obj = read_json(path)
    names = obj.get("names") if isinstance(obj, dict) else obj
    if not isinstance(names, list) or not all(isinstance(x, str) and x.strip() for x in names):
        raise GateError("applied JSON은 회사명 문자열 배열 또는 names 속성으로 구성되어야 합니다")
    return len(names)


def listing(path, *, allow_empty=False):
    columns, rows = records(path)
    if tuple(columns) != COLUMNS:
        raise GateError("목록 CSV의 12개 열과 순서가 원본 스킬 계약과 다릅니다")
    if not rows and not allow_empty:
        raise GateError("빈 목록을 검증할 수 없습니다")
    for i, row in enumerate(rows, 1):
        if row.get("번호") != str(i) or None in row or None in row.values():
            raise GateError(f"목록 CSV 번호 또는 필드 불일치: {i}")
        if not all(row[key].strip() for key in ("기업명", "공고명")):
            raise GateError(f"회사명/공고명 누락: {i}")
    return rows


def collected(work, rows):
    summary_path = work / "summary.json"
    post_path = work / "postings.jsonl"
    if not summary_path.is_file() or not post_path.is_file():
        raise GateError("수집 요약 또는 postings.jsonl 없음")
    summary = read_json(summary_path)
    with post_path.open(encoding="utf-8") as stream:
        posts = [json.loads(line) for line in stream if line.strip()]
    by_id = {}
    source_digest = digest(work / "채용공고.csv")
    for post in posts:
        n = post.get("row_id")
        if type(n) is not int or n not in range(1, len(rows) + 1) or n in by_id:
            raise GateError("공고 row_id가 중복되거나 입력 범위를 벗어났습니다")
        if post.get("key") != f"{source_digest}:{n}":
            raise GateError(f"수집 기록의 입력 CSV 해시 불일치: {n}")
        state = post.get("status")
        if state not in KNOWN:
            raise GateError(f"미집계/알 수 없는 수집 상태: row_id {n}: {state}")
        if state in REVIEWABLE and not (post.get("text") or "").strip():
            raise GateError(f"본문 수집 성공이라지만 본문이 없음: {n}")
        by_id[n] = post
    if set(by_id) != set(range(1, len(rows) + 1)):
        raise GateError("수집 단계에서 처리되지 않은 공고가 존재합니다")
    if (summary.get("input_rows") != len(rows)
            or summary.get("selected_rows") != len(rows)
            or summary.get("postings") != len(rows)):
        raise GateError("summary.json 집계와 입력 행 수가 다릅니다")
    counts = {s: sum(p["status"] == s for p in posts) for s in sorted({p["status"] for p in posts})}
    if summary.get("statuses") != counts:
        raise GateError("summary.json 상태별 집계와 실제 공고 레코드가 다릅니다")
    return by_id, counts


def packed(work, posts):
    nonit = work / "nonit_titles.md"
    unavailable = work / "unavailable.md"
    batch_dir = work / "batches"
    if not (nonit.is_file() and unavailable.is_file() and batch_dir.is_dir()):
        raise GateError("pack_batches.py의 필수 산출물이 없습니다")
    batches = sorted(batch_dir.glob("batch_*.md"))
    chunks = [nonit.read_text(encoding="utf-8"),
              unavailable.read_text(encoding="utf-8")]
    chunks.extend(p.read_text(encoding="utf-8") for p in batches)
    from collections import Counter
    def ids(text):
        return Counter(int(n) for n in re.findall(r"(?m)^### #(\d+) ", text))
    actual = [ids(chunk) for chunk in chunks]
    combined = sum(actual, Counter())
    if set(combined) - set(posts):
        raise GateError("배치에 등록되지 않은 row_id 존재")
    for row_id, post in posts.items():
        expected = actual[1][row_id] if post["status"] not in REVIEWABLE else actual[0][row_id] + sum(c[row_id] for c in actual[2:])
        if expected == 0:
            raise GateError(f"배치에서 누락된 공고: row_id {row_id}")
        if expected != 1 or combined[row_id] != 1:
            raise GateError(f"배치에서 중복/잘못 분류된 공고: row_id {row_id}")
    return [nonit, unavailable, *batches]


def verify_judgments(path, posts):
    data = read_json(path)
    if not isinstance(data, list):
        raise GateError("판정 JSON은 배열이어야 합니다")
    found = {}
    for item in data:
        if not isinstance(item, dict) or type(item.get("row_id")) is not int:
            raise GateError("판정의 row_id는 정수여야 합니다")
        n = item["row_id"]
        if n in found or n not in posts:
            raise GateError(f"판정 row_id 중복 또는 미등록: {n}")
        decision = item.get("decision")
        if decision not in {"pass", "check", "insufficient", "far", "exclude"}:
            raise GateError(f"판정 유형 미기재/오류: {n}")
        status = posts[n]["status"]
        readable = status in REVIEWABLE or (status == "image" and item.get("image_reviewed") is True)
        if not readable and decision not in {"insufficient", "check"}:
            raise GateError(f"본문 미판독 공고를 확정 판정함: {n} ({status})")
        if not readable and any(
            x.get("score") is not None for x in item.get("evidence", {}).values()
            if isinstance(x, dict)
        ):
            raise GateError(f"본문 미판독 공고에 근거 없는 점수가 있습니다: {n}")
        if not (item.get("summary") or item.get("evidence")):
            raise GateError(f"판정 사유가 없는 공고: {n}")
        found[n] = item
    if set(found) != set(posts):
        missing = sorted(set(posts) - set(found))
        raise GateError(f"판정 JSON에 빠진 공고: {missing}")
    return data


def verify_outputs(paths, rows, scope):
    ranks_path, evidence_path = paths
    headers, ranks = records(ranks_path)
    eheaders, proof = records(evidence_path)
    if len(ranks) != len(rows) or "Notion 조회" not in headers or "구간" not in headers:
        raise GateError("순위 CSV 행 수 또는 필수 열 오류")
    if not {"row_id", "공고ID", "출처", "Notion 조회"}.issubset(eheaders):
        raise GateError("근거 CSV 누락 또는 필수 열 오류")
    ids = [int(item["row_id"]) for item in ranks]
    if sorted(ids) != list(range(1, len(rows) + 1)):
        raise GateError("순위 CSV row_id 누락/중복")
    proof_ids = {int(item["row_id"]) for item in proof}
    if proof_ids != set(ids):
        raise GateError("근거 CSV row_id 연결 불일치")
    rank_ids = {int(row["row_id"]): row["공고ID"] for row in ranks}
    if any(row["공고ID"] != rank_ids[int(row["row_id"])] for row in proof):
        raise GateError("순위·근거 CSV 공고ID 불일치")
    if any(source["공고ID"] and rank_ids[i] != source["공고ID"]
           for i, source in enumerate(rows, 1)):
        raise GateError("원본 목록과 결과 CSV 공고ID 불일치")
    if any(r.get("Notion 조회") != scope for r in ranks + proof):
        raise GateError("Notion 조회 범위가 입력과 다릅니다")
    if any(r.get("수집상태") in {"not_collected", "", None} for r in ranks):
        raise GateError("미실행 수집 기록이 순위 CSV에 포함됨")
    if any(not r.get("출처") for r in proof):
        raise GateError("근거 출처가 누락됨")
    ranked = [r for r in ranks if r["구간"] == "순위권"]
    if sorted(int(r["순위"]) for r in ranked) != list(range(1, len(ranked) + 1)):
        raise GateError("순위권 순위 번호 불연속")
    if any(float(r.get("사실확인률") or 0) < 50 for r in ranked):
        raise GateError("사실 확인률이 50% 미만인 순위권 공고 존재")
    return {"total": len(ranks), "ranking_rows": len(ranks), "evidence_rows": len(proof), "ranked": len(ranked),
            "zones": {zone: sum(r["구간"] == zone for r in ranks)
                      for zone in sorted({r["구간"] for r in ranks})}}


def command(state, path, label, argv, validator):
    state["steps"][label] = {"status": "running", "command": argv, "started": now(),
                              "script_sha256": digest(path)}
    save_json(Path(state["work"]) / "manifest.json", state)
    try:
        proc = subprocess.run(argv, capture_output=True, text=True, timeout=10_800 if label == "collect" else 1800, check=False)
        state["steps"][label]["exit_code"] = proc.returncode
        state["steps"][label]["stdout_tail"] = proc.stdout[-3000:]
        state["steps"][label]["stderr_tail"] = proc.stderr[-3000:]
        if proc.returncode:
            raise GateError(f"{label} 종료 코드 {proc.returncode}: {proc.stderr[-600:]}")
        files = validator()
        state["steps"][label].update(status="verified", finished=now(),
                                      artifacts=artifact_hashes(files))
    except Exception as exc:
        state["steps"][label].update(status="failed", finished=now(), error=str(exc))
        if label == "collect":
            work = Path(state["work"])
            state["steps"][label]["checkpoints"] = artifact_hashes(
                [work / name for name in COLLECT_CACHE if (work / name).is_file()])
        state["status"] = "failed"
        save_json(Path(state["work"]) / "manifest.json", state)
        raise
    save_json(Path(state["work"]) / "manifest.json", state)


def preflight(state):
    verify_hashes(state["inputs"], "입력")
    verify_hashes(state["scripts"], "스크립트")
    for label in ("build", "collect", "pack"):
        step = state["steps"].get(label)
        if step and step.get("status") == "verified":
            verify_hashes(step["artifacts"], label)
    verify_hashes(state["steps"].get("collect", {}).get("checkpoints", {}), "collect checkpoint")


def verify_build(work, state):
    csv_path = work / "채용공고.csv"
    report_path = work / "input-report.json"
    report = read_json(report_path)
    expected = [(Path(name).name, state["inputs"][name]) for name in state["input_html"]]
    actual = [(item["name"], item.get("sha256")) for item in report["files"]]
    if expected != actual:
        raise GateError("파일별 추출 보고서와 입력 해시 불일치")
    rows = listing(csv_path, allow_empty=True)
    if len(rows) > report["unique_rows"] or not any(
            item["extracted"] or item["status"] == "empty" for item in report["files"]):
        state["extraction"] = report
        raise GateError("검증할 수 있는 목록이 없습니다. input-report.json에서 파일별 결과를 확인하세요")
    state["extraction"] = report
    return [csv_path, report_path]


def start(args):
    work = args.out.resolve()
    manifest_path = work / "manifest.json"
    if args.resume:
        if not manifest_path.is_file():
            raise GateError("재개할 manifest.json이 없습니다")
        state = read_json(manifest_path)
        state["work"] = str(work)
        if getattr(args, "repair_pack", False) and (
                state["steps"].get("pack", {}).get("status") != "failed"
                or any(state["steps"].get(k, {}).get("status") != "verified" for k in ("build", "collect"))):
            raise GateError("pack 복구는 build/collect 검증 완료 및 pack 실패 상태에서만 허용")
        preflight(state)
        if state.get("status") in {"complete", "partial"}:
            raise GateError("이미 최종 결과가 생성됐습니다. 새 작업 폴더를 사용하세요")
        if state["steps"].get("build", {}).get("status") != "verified" and (work / "채용공고.csv").exists():
            raise GateError("검증되지 않은 기존 CSV가 있습니다. 새 작업 폴더를 사용하세요")
        for label in ("collect", "pack"):
            previous = state["steps"].get(label, {})
            if previous.get("status") in {"running", "failed"}:
                state.setdefault("recovery", []).append({"at": now(), "stage": label, "previous_step": previous})
        collect_step = state["steps"].get("collect", {})
        if collect_step.get("status") not in {"verified"}:
            sealed = collect_step.get("checkpoints", {})
            unsealed = [work / name for name in COLLECT_CACHE
                        if (work / name).exists() and str(work / name) not in sealed]
            if unsealed:
                from tempfile import mkdtemp
                archive = Path(mkdtemp(prefix="interrupted-collect-", dir=work))
                for path in unsealed:
                    path.rename(archive / path.name)
    else:
        if work.exists() and any(work.iterdir()):
            raise GateError("출력 폴더가 비어 있지 않습니다. 새 폴더 또는 --resume을 사용하세요")
        count = applied_count(args.applied)
        scope = check_scope(args.notion_scope, count)
        html_files = [p.resolve() for p in args.html]
        if not html_files or any(not p.is_file() or p.suffix.lower() not in {".html", ".htm"} for p in html_files):
            raise GateError("유효한 HTML 파일을 하나 이상 지정해야 합니다")
        work.mkdir(parents=True, exist_ok=True)
        state = {
            "version": 1, "created": now(), "status": "running",
            "work": str(work), "scope": scope,
            "input_html": [str(p) for p in html_files],
            "applied": str(args.applied.resolve()),
            "applied_count": count,
            "inputs": artifact_hashes([*html_files, args.applied]),
            "scripts": artifact_hashes(SCRIPTS),
            "steps": {},
        }
        save_json(manifest_path, state)

    state["status"] = "running"
    save_json(manifest_path, state)
    scope = state["scope"]
    csv_path = work / "채용공고.csv"
    argv = [sys.executable, "-I", str(BUILD), "--latest", *state["input_html"],
            "--applied", state["applied"], "--output", str(csv_path),
            "--skills-dir", str(ROOT), "--report", str(work / "input-report.json")]
    if state["steps"].get("build", {}).get("status") != "verified":
        command(state, BUILD, "build", argv, lambda: verify_build(work, state))
    rows = listing(csv_path, allow_empty=bool(state.get("extraction")))
    state["listing_rows"] = len(rows)
    extract = state.get("extraction", {})
    unique = extract.get("unique_rows")
    state["listing_counts"] = {"extracted_unique": unique,
                               "applied_companies_excluded": unique - len(rows) if type(unique) is int else None,
                               "preselection_excluded": 0}
    save_json(manifest_path, state)
    if state["steps"].get("collect", {}).get("status") != "verified":
        argv = [sys.executable, "-I", str(COLLECT), str(csv_path), "--out", str(work),
                "--sleep", str(args.sleep)]
        argv.extend(["--workers", str(getattr(args, "collect_workers", 2))])
        if getattr(args, "collect_profile", False):
            argv.append("--profile")
        if getattr(args, "collect_reuse_https", False):
            argv.append("--reuse-https")
        command(state, COLLECT, "collect", argv,
                lambda: ([work / "postings.jsonl", work / "summary.json", work / "companies.jsonl"]
                         + [work / name for name in ("blocked_hosts.json", "collect-profile.json", "list-review.jsonl")
                            if (work / name).is_file()]
                         if collected(work, rows) else []))
    posts, counts = collected(work, rows)
    state["collection"] = counts
    save_json(manifest_path, state)
    if state["steps"].get("pack", {}).get("status") != "verified":
        argv = [sys.executable, "-I", str(PACK), str(csv_path), str(work)]
        command(state, PACK, "pack", argv, lambda: packed(work, posts))
    state["status"] = "awaiting_judgments"
    state["collection"] = counts
    state["listing_rows"] = len(rows)
    save_json(manifest_path, state)
    print(json.dumps({"status": state["status"], "rows": len(rows), "collection": counts,
                      "judgment_input": str(work / "batches"),
                      "unavailable": str(work / "unavailable.md"),
                      "manifest": str(manifest_path)}, ensure_ascii=False))


def finalization_ready(state):
    steps = state.get("steps", {})
    return (all(steps.get(k, {}).get("status") == "verified" for k in ("build", "collect", "pack"))
            and (state.get("status") == "awaiting_judgments"
                 or (state.get("status") == "failed" and steps.get("outputs", {}).get("status") == "failed")))


def validate_finalization(work, state, judgments, checked_date, use_guro=False, weights_path=None, *, require_all=True):
    """Read-only validation using exactly the output script's assessment rules."""
    if not finalization_ready(state):
        raise GateError("수집·배치 검증이 완료되지 않았거나 이미 최종화됐습니다")
    preflight(state)
    rows = listing(work / "채용공고.csv", allow_empty=bool(state.get("extraction")))
    posts, counts = collected(work, rows)
    packed(work, posts)
    # Verify every row and the original output rules before writing any CSV.
    import runpy
    old_path = sys.path[:]
    try:
        ns = runpy.run_path(str(OUTPUT))
    finally:
        sys.path[:] = old_path
    weights = ns["validate_weights"](read_json(weights_path)) if weights_path else None
    errors = []
    records = {}
    if not isinstance(judgments, list):
        return [{"row_id":None, "field":"judgments", "message":"판정 JSON은 배열이어야 합니다"}]
    for item in judgments:
        if not isinstance(item, dict) or type(item.get("row_id")) is not int:
            errors.append({"row_id":None,"field":"row_id","message":"판정 row_id는 정수여야 합니다"})
            continue
        n = item["row_id"]
        if n not in posts or n in records:
            errors.append({"row_id":n,"field":"row_id","message":"중복 또는 등록되지 않은 공고"})
            continue
        records[n] = item
        try:
            decision = item.get("decision")
            if decision not in {"pass","check","insufficient","far","exclude"}:
                raise ValueError("판정 유형 오류")
            if not (item.get("summary") or item.get("evidence")):
                raise ValueError("판정 사유가 없습니다")
            if not isinstance(item.get("evidence", {}), dict):
                raise ValueError("evidence는 객체여야 합니다")
            if any(not isinstance(e, dict) for e in item.get("evidence", {}).values()):
                raise ValueError("각 evidence 항목은 객체여야 합니다")
            if not isinstance(item.get("warnings", []), list) or any(not isinstance(w,str) for w in item.get("warnings",[])):
                raise ValueError("warnings는 문자열 배열이어야 합니다")
            readable = posts[n]["status"] in REVIEWABLE or (posts[n]["status"] == "image" and item.get("image_reviewed") is True)
            if not readable and decision not in {"insufficient","check"}:
                raise ValueError("본문 미판독 공고는 확인 필요 또는 자료 부족만 허용")
            if not readable and any(e.get("score") is not None for e in item.get("evidence",{}).values()):
                raise ValueError("본문 미판독 공고에 근거 없는 점수가 있습니다")
            ns["assess"](item, rows[n-1], posts[n], use_guro, weights)
        except (ValueError, TypeError, KeyError, AttributeError) as exc:
            msg = str(exc)
            field = "evidence.decision.status" if "제외 판정에는 확인된" in msg else "judgment"
            errors.append({"row_id":n,"field":field,"message":msg})
    if require_all:
        for n in sorted(set(posts) - set(records)):
            errors.append({"row_id": n, "field": "row_id", "message": "판정 누락"})
    if not errors and require_all:
        try:
            ns["make_rows"](work/"채용공고.csv", work, judgments, checked_date, use_guro, weights, state["scope"])
        except (ValueError, TypeError, KeyError, AttributeError) as exc:
            errors.append({"row_id":None,"field":"judgments","message":str(exc)})
    return errors


def publish_managed_pair(work, state):
    publication = state["output_publication"]
    source = Path(publication["staging"])
    if source.parent != work or not re.fullmatch(r"\.evaluation-output-[A-Za-z0-9_]+", source.name) or source.is_symlink():
        raise GateError("Invalid managed staging directory")
    paths = [work / name for name in publication["names"]]
    if (len(paths) != 2 or any(path.parent != work or path.is_symlink() for path in paths)
            or not paths[0].name.startswith("순위_") or not paths[1].name.startswith("근거_")):
        raise GateError("Invalid managed output names")
    for target in paths:
        candidate = source / target.name
        checksum = publication["digests"][target.name]
        if target.exists():
            verify_hashes({str(target): checksum}, "published output")
            continue
        verify_hashes({str(candidate): checksum}, "staged output")
        candidate.rename(target)
    sync_dir(work)
    return paths


def finish_output_manifest(work, state, judgments, posts, result):
    state["judgments_sha256"] = digest(judgments)
    state["judgments_path"] = str(judgments.resolve())
    extraction = state.get("extraction", {})
    missing_input = extraction.get("page_gaps") or any(
        item["status"] not in {"ok", "empty"} for item in extraction.get("files", []))
    state["status"] = ("complete" if not missing_input and all(p["status"] in REVIEWABLE for p in posts.values())
                       else "partial")
    state["result"] = result
    state["finished"] = now()
    save_json(work / "manifest.json", state, durable="output_publication" in state)


def recover_managed_outputs(work, state, judgments):
    publication = state.get("output_publication")
    step = state.get("steps", {}).get("outputs", {})
    if not publication or step.get("exit_code") != 0:
        return False
    preflight(state)
    if digest(judgments) != publication["judgments_sha256"]:
        raise GateError("Managed judgments checksum mismatch")
    rows = listing(work / "채용공고.csv", allow_empty=bool(state.get("extraction")))
    posts, _ = collected(work, rows)
    verify_judgments(judgments, posts)
    rank, proof = publish_managed_pair(work, state)
    result = verify_outputs((rank, proof), rows, state["scope"])
    result["paths"] = [str(rank), str(proof)]
    step.update(status="verified", finished=now(), artifacts=artifact_hashes((rank, proof)))
    finish_output_manifest(work, state, judgments, posts, result)
    return True


def finalize(args):
    work = args.out.resolve()
    manifest_path = work / "manifest.json"
    if not manifest_path.is_file():
        raise GateError("시작 단계 manifest.json이 없습니다")
    state = read_json(manifest_path)
    state["work"] = str(work)
    if not finalization_ready(state):
        raise GateError("수집·배치 검증이 완료되지 않았거나 이미 최종화됐습니다")
    preflight(state)
    if any(state["steps"].get(label, {}).get("status") != "verified"
           for label in ("build", "collect", "pack")):
        raise GateError("필수 실행 단계가 검증되지 않았습니다")
    rows = listing(work / "채용공고.csv", allow_empty=bool(state.get("extraction")))
    posts, counts = collected(work, rows)
    packed(work, posts)
    verify_judgments(args.judgments, posts)
    errors = validate_finalization(work, state, read_json(args.judgments), args.date.isoformat(), args.guro_estimate, args.weights)
    if errors:
        raise GateError(json.dumps({"error":"INVALID_JUDGMENTS","errors":errors}, ensure_ascii=False))
    if state["steps"].get("outputs", {}).get("status") == "failed":
        state.setdefault("recovery", []).append({"at":now(),"stage":"outputs","previous_step":state["steps"]["outputs"]})
    state["status"] = "running"
    save_json(manifest_path,state)
    managed = getattr(args, "managed_outputs", False)
    output_dir = Path(tempfile.mkdtemp(prefix=".evaluation-output-", dir=work)) if managed else work
    argv = [sys.executable, "-I", str(OUTPUT), str(work / "채용공고.csv"),
            str(work), str(args.judgments.resolve()), "--date", args.date.isoformat(),
            "--out-dir", str(output_dir), "--notion-scope", state["scope"]]
    if args.guro_estimate:
        argv.append("--guro-estimate")
    if args.weights:
        argv.extend(["--weights", str(args.weights.resolve())])
    result = {}
    def check_result():
        step = state["steps"]["outputs"]
        data = json.loads(step.get("stdout_tail") or "{}")
        rank, proof = Path(data["ranking"]), Path(data["evidence"])
        if any(p.parent.resolve() != output_dir or p.is_symlink() for p in (rank, proof)):
            raise GateError("결과가 작업 폴더 밖에 만들어졌습니다")
        result.update(verify_outputs((rank, proof), rows, state["scope"]))
        if managed:
            if any((work / p.name).exists() for p in (rank, proof)):
                raise GateError("Managed output name is already in use")
            for path in (rank, proof):
                with path.open("rb") as handle:
                    os.fsync(handle.fileno())
            sync_dir(output_dir)
            state["output_publication"] = {
                "staging": str(output_dir), "names": [rank.name, proof.name],
                "digests": {p.name: digest(p) for p in (rank, proof)},
                "judgments_sha256": digest(args.judgments),
            }
            save_json(manifest_path, state, durable=True)
            rank, proof = publish_managed_pair(work, state)
        result["paths"] = [str(rank), str(proof)]
        return [rank, proof]

    command(state, OUTPUT, "outputs", argv, check_result)
    finish_output_manifest(work, state, args.judgments, posts, result)
    print(json.dumps({"status": state["status"], "result": result,
                      "collection": counts, "manifest": str(manifest_path)}, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    first = sub.add_parser("start", help="Notion snapshot + HTML -> checked build/collect/pack")
    first.add_argument("--html", nargs="+", type=Path)
    first.add_argument("--applied", type=Path)
    first.add_argument("--notion-scope")
    first.add_argument("--out", type=Path, required=True)
    first.add_argument("--collect-workers", type=int, choices=(1, 2), default=2)
    first.add_argument("--collect-profile", action="store_true")
    first.add_argument("--collect-reuse-https", action="store_true")
    first.add_argument("--sleep", type=float, default=2.0)
    first.add_argument("--resume", action="store_true")
    first.add_argument("--repair-pack", action="store_true", help="resume only a failed Pack with unchanged script hashes")
    final = sub.add_parser("finalize", help="verified stages + reviewed judgments -> outputs")
    final.add_argument("--out", type=Path, required=True)
    final.add_argument("--judgments", type=Path, required=True)
    final.add_argument("--date", type=date.fromisoformat, default=date.today())
    final.add_argument("--guro-estimate", action="store_true")
    final.add_argument("--managed-outputs", action="store_true", help=argparse.SUPPRESS)
    final.add_argument("--weights", type=Path)
    status = sub.add_parser("status", help="read last manifest without executing")
    status.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.action == "start":
            if args.repair_pack and not args.resume:
                parser.error("--repair-pack requires --resume")
            if not args.resume and (not args.html or not args.applied or not args.notion_scope):
                parser.error("start requires --html, --applied, --notion-scope")
            start(args)
        elif args.action == "finalize":
            finalize(args)
        else:
            obj = read_json(args.out / "manifest.json")
            print(json.dumps({"status": obj.get("status"), "steps": obj.get("steps"),
                              "collection": obj.get("collection"), "result": obj.get("result")},
                             ensure_ascii=False, indent=2, default=str))
    except (OSError, ValueError, KeyError, TypeError, GateError, subprocess.TimeoutExpired) as exc:
        print(f"HARNESS BLOCKED: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
