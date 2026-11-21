"""Write the postings that appear for the first time in the latest CSV."""

import argparse
import csv
from pathlib import Path
import unicodedata
from urllib.parse import parse_qsl, urlsplit


COLUMNS = (
    "번호", "페이지", "기업명", "공고명", "근무지역", "경력", "학력",
    "고용형태", "직무태그", "마감표시", "공고ID", "공고URL",
)
PLATFORMS = {"saramin.co.kr", "jobkorea.co.kr", "wanted.co.kr", "linkareer.com"}


def normalized_text(value):
    return " ".join(unicodedata.normalize("NFC", value).split()).casefold()


def posting_keys(row):
    keys = set()
    company = normalized_text(row["기업명"])
    title = normalized_text(row["공고명"])
    if company and title:
        keys.add(("company-title", company, title))

    try:
        url = urlsplit(row["공고URL"].strip())
        host = url.hostname
        port = url.port
    except ValueError:
        return keys

    if url.scheme in {"http", "https"} and host:
        if host.removeprefix("www.") in PLATFORMS:
            host = host.removeprefix("www.")
        query = tuple(sorted(
            (key, value) for key, value in parse_qsl(url.query, keep_blank_values=True)
            if not key.lower().startswith("utm_")
        ))
        keys.add(("url", host, port, url.path.rstrip("/"), query))
        job_id = row["공고ID"].strip()
        if job_id:
            keys.add(("site-id", host, port, job_id))
    return keys


def read_csv(path):
    try:
        with path.open(encoding="utf-8-sig", newline="") as file:
            reader = csv.DictReader(file, strict=True)
            header = reader.fieldnames
            if not header or len(header) != len(COLUMNS) or set(header) != set(COLUMNS):
                raise ValueError("html-job-list-to-csv의 12개 열을 확인하세요.")
            rows = []
            for row in reader:
                if None in row or None in row.values():
                    raise ValueError(f"{reader.line_num}번째 줄의 열 개수가 헤더와 다릅니다.")
                rows.append(row)
            return rows
    except (OSError, ValueError, csv.Error) as error:
        raise ValueError(f"{path}: {error}") from error


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous", type=Path, help="이전 CSV")
    parser.add_argument("latest", type=Path, help="최신 CSV")
    parser.add_argument("--output", required=True, type=Path, help="새 결과 CSV")
    args = parser.parse_args()

    try:
        previous = read_csv(args.previous)
        latest = read_csv(args.latest)
    except ValueError as error:
        parser.exit(1, f"{error}\n")

    previous_keys = set()
    previous_unknown = 0
    for row in previous:
        keys = posting_keys(row)
        previous_keys.update(keys)
        previous_unknown += not keys

    latest_keys = set()
    new_rows = []
    previous_duplicates = latest_duplicates = latest_unknown = 0
    for row in latest:
        keys = posting_keys(row)
        if keys & previous_keys:
            previous_duplicates += 1
        elif keys & latest_keys:
            latest_duplicates += 1
        else:
            new_rows.append(row)
            latest_unknown += not keys
        latest_keys.update(keys)

    try:
        with args.output.open("x", encoding="utf-8-sig", newline="") as file:
            writer = csv.writer(file)
            writer.writerow(COLUMNS)
            for number, row in enumerate(new_rows, 1):
                writer.writerow([number, *(row[column] for column in COLUMNS[1:])])
    except OSError as error:
        parser.exit(1, f"{args.output}: {error}\n")

    print(f"이전 {len(previous)}건, 최신 {len(latest)}건")
    print(f"이전과 중복 {previous_duplicates}건, 최신 내 중복 {latest_duplicates}건, 신규 {len(new_rows)}건")
    print(f"식별 정보 부족 {previous_unknown + latest_unknown}건 (이전 {previous_unknown}건, 최신 {latest_unknown}건)")
    print(f"결과 → {args.output}")


if __name__ == "__main__":
    main()
