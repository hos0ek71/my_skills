#!/usr/bin/env python3
"""공고 제목 선별 목록과 본문 검토 묶음을 만든다."""
import argparse
import re
import sys
from textwrap import indent
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from collect_postings import load_run, strip_personal


REVIEWABLE = {"ok", "mixed"}
IT_TITLE = re.compile(
    r"개발|엔지니어|서버|네트워크|클라우드|인프라|시스템|테스트|운영|유지보수|보안|"
    r"기술지원|헬프데스크|웹|앱|프로그래|데이터|소프트웨어|솔루션|전산|정보|"
    r"(?<![a-z])(?:SI|SM|QA|IT|DBA|DevOps|Java|Python|AI)(?![a-z])",
    re.IGNORECASE,
)


def title(row):
    return row.get("공고명") or row.get("직무(공고)") or row.get("제목") or ""


def safe_heading(row_id, company, job_title):
    # Keep generated identity outside the privacy filter; never strip the row marker.
    label = f"{company} | {job_title or '제목 미확인'}"
    # Titles are job metadata, not contact lines. Redact actual contact values.
    label = re.sub(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", "[이메일 제거]", label)
    label = re.sub(r"0\d{1,2}[-.\s]?\d{3,4}[-.\s]?\d{4}", "[전화번호 제거]", label)
    label = " ".join(label.split()) or "[제목 정보 제거]"
    return f"### #{row_id} {label}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    parser.add_argument("scratch", type=Path)
    parser.add_argument("--size", type=int, default=15)
    parser.add_argument("--include", default="", help="채점 묶음으로 보낼 선별 후보 row_id 목록")
    args = parser.parse_args()
    try:
        included = {int(item.strip()) for item in args.include.split(",") if item.strip()}
        rows, name_col, _, _, posts = load_run(args.csv, args.scratch)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    if args.size < 1:
        parser.error("--size는 1 이상이어야 합니다.")

    candidates, review, unavailable = {}, [], []
    for row_id, row in enumerate(rows, 1):
        post = posts.get(row_id, {})
        status = post.get("status", "not_collected")
        heading = safe_heading(row_id, row[name_col], title(row))
        source = strip_personal(post.get("source_url", ""))
        body = post.get("text", "")
        if status not in REVIEWABLE:
            unavailable.append(f"{heading}\n{status} | {source} | {post.get('error', '')}")
            continue
        meta = " | ".join(f"{key} {row[key]}" for key in
                          ("근무지역", "경력", "학력", "고용형태", "마감표시", "직무태그") if row.get(key))
        record = f"{heading}\n{status} | {source}\n{strip_personal(meta)}\n"
        flags = post.get("flags", {})
        if flags:
            record += "필터 후보: " + " / ".join(flags) + "\n"
        if not IT_TITLE.search(title(row)):
            candidates[row_id] = record + indent(body[:600], "    ")
            if row_id not in included:
                continue
        review.append(record + indent(body, "    "))
    if included - candidates.keys():
        parser.error(f"제목 선별 후보에 없는 row_id: {sorted(included - candidates.keys())}")

    (args.scratch / "nonit_titles.md").write_text("\n\n".join(v for k,v in candidates.items() if k not in included), encoding="utf-8")
    (args.scratch / "unavailable.md").write_text("\n\n".join(unavailable), encoding="utf-8")
    batches = args.scratch / "batches"
    batches.mkdir(exist_ok=True)
    current = set()
    for index, start in enumerate(range(0, len(review), args.size), 1):
        batch = batches / f"batch_{index:02d}.md"
        batch.write_text("\n\n".join(review[start:start + args.size]), encoding="utf-8")
        current.add(batch)
    for obsolete in set(batches.glob("batch_*.md")) - current:
        if re.fullmatch(r"batch_\d+\.md", obsolete.name):
            obsolete.unlink()
    print(f"제목 선별 {len(candidates)}건, 본문 검토 {len(review)}건, 수집 확인 필요 {len(unavailable)}건")


if __name__ == "__main__":
    main()
