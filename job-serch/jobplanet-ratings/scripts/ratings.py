#!/usr/bin/env python3
"""순위 CSV의 순위권 회사를 뽑고, 브라우저로 조사한 잡플래닛 평점을 별도 CSV로 쓴다.

  targets <순위.csv> --out <대상.json>
  write   <순위.csv> <조사.json> [--out-dir <폴더>] --date YYYY-MM-DD
"""
import argparse
import csv
import json
import re
import sys
import unicodedata
from datetime import date
from pathlib import Path

ZONE = "순위권"
STATUSES = {"확인", "평점 없음", "검색 결과 없음", "후보 확인 필요", "차단"}
COMPANY_URL = re.compile(r"^https://www\.jobplanet\.co\.kr/companies/\d+(?:/[\w-]+)?/?$")
LEGAL_FORMS = re.compile(
    r"\((?:주|유|사|재|합)\)|주식회사|유한책임회사|유한회사|합자회사|합명회사|사단법인|재단법인"
)
COLUMNS = ("순위", "회사명", "row_id", "공고 URL", "근무지", "잡플래닛 기업명", "평점",
           "업종·지역", "사원수", "설립", "잡플래닛 URL", "상태", "확인일", "비고")


def company_key(name):
    text = LEGAL_FORMS.sub("", unicodedata.normalize("NFKC", name or ""))
    return re.sub(r"[\s·.,'\"()\[\]{}-]+", "", text).casefold()


def safe(value):
    value = "" if value is None else str(value)
    return "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) else value


def ranked_companies(path):
    with path.open(encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file))
    if rows and not {"구간", "순위", "회사명", "row_id"} <= rows[0].keys():
        raise ValueError(f"{path}: rank-companies 순위 CSV(구간·순위·회사명·row_id 열)가 아닙니다.")
    companies = {}
    for row in rows:
        if row["구간"] != ZONE:
            continue
        key = company_key(row["회사명"])
        item = companies.setdefault(key, {
            "회사명": row["회사명"], "순위": int(row["순위"]), "row_ids": [],
            "공고 URL": row.get("공고 URL", ""), "근무지": row.get("근무지", ""),
        })
        item["row_ids"].append(int(row["row_id"]))
    return sorted(companies.values(), key=lambda item: item["순위"])


def validate(record):
    status = record.get("status")
    if status not in STATUSES:
        raise ValueError(f"{record.get('회사명')}: status는 {sorted(STATUSES)} 중 하나여야 합니다.")
    if status == "확인":
        rating = record.get("rating")
        if isinstance(rating, bool) or not isinstance(rating, (int, float)) or not 0 <= rating <= 5:
            raise ValueError(f"{record['회사명']}: 확인된 평점은 0~5 숫자여야 합니다.")
    elif record.get("rating") is not None:
        raise ValueError(f"{record['회사명']}: '{status}' 상태에는 평점을 적지 않습니다.")
    if status in {"확인", "평점 없음"}:
        if not COMPANY_URL.match(record.get("url") or ""):
            raise ValueError(f"{record['회사명']}: 잡플래닛 기업 페이지 URL이 필요합니다.")
        if not (record.get("jobplanet_name") or "").strip():
            raise ValueError(f"{record['회사명']}: 잡플래닛에 표시된 기업명이 필요합니다.")
    if status in {"후보 확인 필요", "차단"} and not (record.get("note") or "").strip():
        raise ValueError(f"{record['회사명']}: '{status}' 상태에는 비고(후보·차단 사유)가 필요합니다.")


def write(ranking, research, out_dir, checked):
    targets = ranked_companies(ranking)
    records = {}
    for record in json.loads(research.read_text(encoding="utf-8")):
        validate(record)
        records[company_key(record["회사명"])] = record
    missing = [t["회사명"] for t in targets if company_key(t["회사명"]) not in records]
    if missing:
        raise ValueError("조사 결과가 없는 순위권 회사: " + ", ".join(missing))
    extra = records.keys() - {company_key(t["회사명"]) for t in targets}
    if extra:
        raise ValueError("순위권이 아닌 회사가 조사 결과에 있습니다: "
                         + ", ".join(records[key]["회사명"] for key in extra))

    stem = ranking.stem.removeprefix("순위_")
    for version in range(1, sys.maxsize):
        path = out_dir / f"잡플래닛_{stem}{'' if version == 1 else f'_{version}'}.csv"
        try:
            file = path.open("x", encoding="utf-8-sig", newline="")
        except FileExistsError:
            continue
        break
    with file:
        writer = csv.writer(file)
        writer.writerow(COLUMNS)
        for target in targets:
            record = records[company_key(target["회사명"])]
            writer.writerow([safe(value) for value in (
                target["순위"], target["회사명"], ", ".join(map(str, target["row_ids"])),
                target["공고 URL"], target["근무지"], record.get("jobplanet_name", ""),
                record.get("rating", ""), record.get("industry_region", ""),
                record.get("employees", ""), record.get("founded", ""), record.get("url", ""),
                record["status"], record.get("checked") or checked, record.get("note", ""),
            )])
    counts = {status: sum(r["status"] == status for r in records.values()) for status in STATUSES}
    return dict(output=str(path), companies=len(targets), statuses=counts)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    pick = sub.add_parser("targets")
    pick.add_argument("ranking", type=Path)
    pick.add_argument("--out", required=True, type=Path)
    out = sub.add_parser("write")
    out.add_argument("ranking", type=Path)
    out.add_argument("research", type=Path)
    out.add_argument("--out-dir", type=Path)
    out.add_argument("--date", required=True, type=date.fromisoformat)
    args = parser.parse_args()
    try:
        if args.command == "targets":
            targets = ranked_companies(args.ranking)
            with args.out.open("x", encoding="utf-8") as file:
                json.dump(targets, file, ensure_ascii=False, indent=1)
            result = dict(output=str(args.out), companies=len(targets))
        else:
            result = write(args.ranking, args.research, args.out_dir or args.ranking.parent,
                           args.date.isoformat())
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
