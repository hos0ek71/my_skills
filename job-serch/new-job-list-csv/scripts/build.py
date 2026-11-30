"""Convert saved recruitment lists and drop companies already in the Notion applied list."""

import argparse
import csv
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys
import tempfile
import unicodedata


LEGAL_FORMS = re.compile(
    r"\((?:주|유|사|재|합)\)|주식회사|유한책임회사|유한회사|합자회사|합명회사|사단법인|재단법인"
)


def company_key(name):
    """Normalize a company name so '(주)카카오', '㈜ 카카오', '주식회사 카카오' match."""
    text = unicodedata.normalize("NFKC", name or "")
    text = LEGAL_FORMS.sub("", text)
    return re.sub(r"[\s·.,'\"()\[\]{}-]+", "", text).casefold()


def read_applied(path):
    """Read company names exported from the Notion '지원한 회사 목록' database."""
    data = json.loads(path.read_text(encoding="utf-8"))
    names = data.get("names") if isinstance(data, dict) else data
    if not isinstance(names, list) or not all(isinstance(name, str) for name in names):
        raise ValueError(f"{path}: 회사명 문자열 배열 또는 {{\"names\": [...]}} 형식이어야 합니다.")
    applied = {}
    for name in names:
        key = company_key(name)
        if key:
            applied.setdefault(key, name.strip())
    return applied


def snapshot_csv(sources, output, extractor, report=None):
    if any(source.suffix.lower() == ".csv" for source in sources):
        raise ValueError("최신 목록에는 HTML 또는 수동 추출 JSON을 지정하세요.")

    # The extractor's CLI requires a row. Reuse its schema for a verified empty list.
    if not report and all(source.suffix.lower() == ".json" for source in sources):
        extract = runpy.run_path(str(extractor))
        try:
            empty = not any(extract["read_rows"](source) for source in sources)
        except (OSError, ValueError, RecursionError):
            empty = False  # The extraction CLI reports the specific input and error.
        if empty:
            with output.open("x", encoding="utf-8-sig", newline="") as file:
                csv.writer(file).writerow(extract["COLUMNS"])
            for source in sources:
                print(f"{source.name}: 0건", flush=True)
            return output

    command = [sys.executable, str(extractor), *map(str, sources), "--output", str(output)]
    if report:
        command.extend(["--report", str(report)])
    subprocess.run(command, check=True)
    return output


def drop_applied(snapshot, output, applied):
    with snapshot.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        columns, rows = reader.fieldnames, list(reader)
    kept, removed, similar = [], [], []
    for row in rows:
        name = company_key(row.get("기업명", ""))
        if name and name in applied:
            removed.append((row["기업명"], row.get("공고명", ""), applied[name]))
            continue
        near = [label for other, label in applied.items()
                if name and min(len(name), len(other)) >= 2 and (name in other or other in name)]
        if near:
            similar.append((row["기업명"], row.get("공고명", ""), near))
        kept.append(row)
    with output.open("x", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=columns)
        writer.writeheader()
        for number, row in enumerate(kept, 1):
            writer.writerow({**row, "번호": str(number)})
    return dict(
        extracted=len(rows), kept=len(kept), applied_names=len(applied),
        removed=[dict(기업명=c, 공고명=t, 지원목록=a) for c, t, a in removed],
        similar_kept=[dict(기업명=c, 공고명=t, 지원목록_유사=n) for c, t, n in similar],
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--latest", nargs="+", required=True, type=Path, help="최신 목록 HTML/JSON")
    parser.add_argument("--applied", required=True, type=Path,
                        help="Notion '지원한 회사 목록'에서 읽은 회사명 JSON 배열")
    parser.add_argument("--output", required=True, type=Path, help="순위 평가에 사용할 공고 CSV")
    parser.add_argument("--report", type=Path, help="Save per-file parse diagnostics and deduplicate.")
    parser.add_argument("--skills-dir", type=Path, help="html-job-list-to-csv가 설치된 상위 폴더")
    args = parser.parse_args()

    if args.output.exists() or args.output.is_symlink():
        parser.exit(1, f"{args.output}: 이미 존재하는 경로입니다. 새 이름을 지정하세요.\n")

    default_home = os.environ.get("CODEX_HOME") or Path.home() / ".codex"
    skills = args.skills_dir or Path(default_home) / "skills"
    extractor = skills / "html-job-list-to-csv" / "scripts" / "extract.py"
    if not extractor.is_file():
        parser.exit(1, f"{extractor}: 기존 스킬의 스크립트 경로를 확인하세요.\n")

    try:
        applied = read_applied(args.applied)
        with tempfile.TemporaryDirectory(prefix="new-job-list-csv-") as directory:
            latest = snapshot_csv(args.latest, Path(directory) / "latest.csv", extractor, args.report)
            report = drop_applied(latest, args.output, applied)
    except subprocess.CalledProcessError as error:
        return error.returncode
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    if args.report:
        report = {**report, "removed": len(report["removed"]), "similar_kept": len(report["similar_kept"])}
    print(json.dumps(report, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
