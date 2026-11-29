#!/usr/bin/env python3
"""공고별 판단 JSON을 검증하고 새 순위·근거 CSV를 만든다."""
import argparse
import csv
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from collect_postings import MAIN, load_run, posting_id, strip_personal
from pack_batches import REVIEWABLE, title
from score import FACT, calculate, validate_weights


SCORE_COLUMNS = dict(job="업무적합", fit="요건적합", work="워라벨(사실)", growth="성장(사실)",
                     commute="통근", benefits="복지(사실)")
DETAIL_COLUMNS = dict(decision="하드필터", penalty="감점", business="하는 일",
                      workplace="근무지", pay="연봉(공고)", reply="회사 제공 응답", identity="동일법인확인")
STATES = {"확인된 사실", "합리적 추론", "미확인", "상충", "후기", "회사 제공 응답"}
ZONES = ("순위권", "확인 필요", "데이터 부족", "직무 거리 큼(채점 생략)", "제외")
RANK_COLUMNS = (
    "row_id", "공고ID", "구간", "순위", "회사명", "공고 URL", "직무(공고)", "총점", "확인률",
    "사실확인률", *SCORE_COLUMNS.values(), "감점",
    "하드필터", "하는 일", "근무지", "통근시간·방식", "연봉(공고)", "사원수",
    "후기(직접 입력)", "사원수(직접 입력)", "같은 회사 다른 공고", "수집상태", "이미지 공고",
    "동일법인확인", "회사 제공 응답", "핵심근거", "주의", "확인일", "Notion 조회",
)
EVIDENCE_COLUMNS = ("row_id", "공고ID", "회사명", "항목", "값", "정보상태", "출처",
                    "확인일", "기준일", "점수", "비고", "Notion 조회")
GURO_AREAS = {
    5: "구로구",
    4: "금천구 영등포구 양천구 관악구 동작구 강서구 광명시 서초구 강남구 마포구 용산구 중구 종로구 서대문구 안양시 부천시 시흥시",
    3: "송파구 성동구 광진구 동대문구 강동구 성북구 은평구 강북구 수원시 성남시 고양시 과천시",
}


def guro_commute(row, workplace):
    if workplace:
        if workplace.get("status", "확인된 사실") not in {"확인된 사실", "합리적 추론"}:
            return {}
        value, source = workplace["value"], workplace["source"]
    else:
        value, source = row.get("근무지역") or "", "사용자 제공 CSV 근무지역"
    if re.search(r"[,，/·;\n]|전체|또는|복수|본사 기준", value):
        return {}
    match = re.match(r"^\s*(서울(?:특별시|시)?|경기(?:도)?)\s+([가-힣]+[구시])(?=\s|$)", value)
    if match:
        region, area = match.groups()
        if region.startswith("서울") == area.endswith("구"):
            for score, areas in GURO_AREAS.items():
                if area in areas.split():
                    return dict(value=f"{area} 기준 구로구 출발, 행정구역 단위 어림",
                                source=source, status="합리적 추론", score=score)
    return {}


def safe(value):
    if not isinstance(value, str):
        return value
    value = strip_personal(value)
    if value.startswith(("\t", "\r", "\n")) or value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


NOTION_PART = re.compile(r"\S.*?\s(\d+)/(\d+)")


def notion_scope(value):
    """'취업 기준 15/15 · 프로젝트 4/4'처럼 자료별 읽은 행/대상 행을 검증한다."""
    parts = [part.strip() for part in value.split("·")]
    for part in parts:
        match = NOTION_PART.fullmatch(part)
        if not match or int(match[1]) > int(match[2]):
            raise ValueError(f"Notion 조회 범위 형식이 잘못됐습니다: {part!r} (예: 취업 기준 15/15 · 프로젝트 4/4)")
    return " · ".join(parts)


def assess(record, row, post, use_guro, weights):
    status = post.get("status", "not_collected")
    readable = status in REVIEWABLE or (status == "image" and record.get("image_reviewed") is True)
    decision = record.get("decision", "insufficient")
    if decision not in {"pass", "check", "far", "exclude", "insufficient"}:
        raise ValueError("알 수 없는 판정")
    entries = dict(record.get("evidence", {}))
    if entries.keys() - (SCORE_COLUMNS.keys() | DETAIL_COLUMNS.keys()):
        raise ValueError("알 수 없는 근거 항목 또는 후기 점수")
    for key, entry in entries.items():
        state = entry.get("status", "확인된 사실")
        if (state not in STATES or not isinstance(entry.get("value"), str)
                or not entry["value"].strip() or not isinstance(entry.get("source"), str)
                or not entry["source"].strip()):
            raise ValueError(f"{key} 근거에 값·출처·유효한 정보 상태가 필요합니다.")
        if entry.get("score") is not None:
            if key not in FACT or state not in {"확인된 사실", "합리적 추론"}:
                raise ValueError(f"{key} 근거는 점수에 반영할 수 없습니다.")
            if not readable and key != "commute":
                raise ValueError("읽지 않은 공고의 본문 항목을 채점할 수 없습니다.")
    if decision in {"check", "far", "exclude"} and "decision" not in entries:
        raise ValueError("확인 필요·제외·직무 거리 판정에는 사유와 출처가 필요합니다.")
    if decision == "exclude" and entries["decision"].get("status", "확인된 사실") != "확인된 사실":
        raise ValueError("제외 판정에는 확인된 필수 조건이나 근무 조건이 필요합니다.")
    if "reply" in entries and entries["reply"].get("status") != "회사 제공 응답":
        raise ValueError("채용담당자 응답은 회사 제공 응답으로 분류해야 합니다.")
    if not readable and (decision in {"far", "exclude"} or "penalty" in entries):
        raise ValueError("본문을 확인한 뒤 제외·직무 거리·감점을 판단하세요.")
    if decision not in {"far", "exclude"} and use_guro and "commute" not in entries:
        estimate = guro_commute(row, entries.get("workplace", {}))
        if estimate:
            entries["commute"] = estimate
    scores = {key: entry["score"] for key, entry in entries.items() if entry.get("score") is not None}
    if "penalty" in entries and (entries["penalty"].get("status", "확인된 사실") != "확인된 사실"
                                 or decision in {"far", "exclude"}):
        raise ValueError("감점은 채점 대상 공고의 확인된 사실이어야 합니다.")
    if decision in {"far", "exclude"} and scores:
        raise ValueError("직무 거리·제외 구간은 채점하지 않습니다.")
    penalty = 10 if "penalty" in entries else 0
    metrics = calculate(scores, penalty, weights)
    if decision == "exclude":
        zone = 4
    elif decision == "far":
        zone = 3
    elif decision == "check":
        zone = 1
    elif decision == "insufficient" or not readable or metrics["fact_coverage"] < 50:
        zone = 2
    else:
        zone = 0
    return zone, entries, metrics


def make_rows(csv_path, scratch, judgments, checked_date, use_guro, weights, scope):
    rows, name_col, url_col, id_col, posts = load_run(csv_path, scratch)
    records = {}
    for record in judgments:
        row_id = record["row_id"]
        if type(row_id) is not int or not 1 <= row_id <= len(rows) or row_id in records:
            raise ValueError(f"유효하지 않거나 중복된 row_id: {row_id}")
        records[row_id] = record

    original_columns = {}
    used = set(RANK_COLUMNS)
    columns = rows[0] if rows else ()
    for column in columns:
        if column is None:
            raise ValueError("CSV 헤더보다 데이터 열이 더 많습니다.")
        alias = column
        while alias in used:
            alias = f"원본:{alias}"
        original_columns[column] = alias
        used.add(alias)

    ranking, evidence, entities = [], {}, defaultdict(list)
    for row_id, row in enumerate(rows, 1):
        if None in row:
            raise ValueError(f"row_id {row_id}: CSV 헤더보다 데이터 열이 더 많습니다.")
        post = posts.get(row_id, {})
        status = post.get("status", "not_collected")
        record = records.get(row_id, {})
        if not record and status in REVIEWABLE:
            raise ValueError(f"row_id {row_id}: 읽을 수 있는 공고의 판정이 빠졌습니다.")
        try:
            zone, entries, metrics = assess(record, row, post, use_guro, weights)
        except ValueError as error:
            raise ValueError(f"row_id {row_id}: {error}") from error
        pid = post.get("posting_id") or posting_id(row, url_col, id_col)
        url = row.get(url_col) or (MAIN.format(id=pid) if pid else "")
        source = post.get("source_url") or url or "사용자 제공 CSV"
        verified_at = post.get("fetched") or checked_date
        common = {"row_id": row_id, "공고ID": pid, "회사명": row[name_col], "Notion 조회": scope}
        decision = entries.get("decision", {}).get("value", "")
        reasons = [*record.get("warnings", [])]
        if status != "ok":
            reasons.append(f"수집 상태 {status}")
        if re.search(r"인턴|계약|파견|아르바이트|교육생|병역", row.get("고용형태") or ""):
            reasons.append("고용형태 확인 필요")
        identity = entries.get("identity", {})
        entity_id = identity.get("value") if identity.get("status") == "확인된 사실" else None
        if entity_id:
            entities[entity_id].append(row_id)
        item = {
            **{alias: row[key] for key, alias in original_columns.items()},
            **common, "구간": ZONES[zone], "공고 URL": url, "직무(공고)": title(row),
            "총점": metrics["total"] if zone < 3 else None, "확인률": metrics["coverage"],
            "사실확인률": metrics["fact_coverage"], "수집상태": status,
            "이미지 공고": {"image": "예", "mixed": "혼합"}.get(status, ""),
            "하드필터": decision or ("통과" if record.get("decision") == "pass" else "미확인"),
            "핵심근거": record.get("summary") or decision,
            "주의": " / ".join(reasons) or "없음", "확인일": checked_date,
            "동일법인확인": "확인" if entity_id else "동일 법인 미확인",
            "감점": f"10점 차감 / {entries['penalty']['value']}" if "penalty" in entries else "",
            "통근시간·방식": entries.get("commute", {}).get("value", "미확인"),
            "사원수": "미확인",
        }
        evidence[row_id] = [{
            **common, "항목": "공고 본문", "값": status, "정보상태": "확인된 사실" if status == "ok" else "미확인",
            "출처": source, "확인일": verified_at, "비고": post.get("error", ""),
        }]
        for key, label in (SCORE_COLUMNS | DETAIL_COLUMNS).items():
            entry = entries.get(key, {})
            value = entry.get("value", "미확인")
            points = -10 if key == "penalty" and entry else entry.get("score")
            if key in SCORE_COLUMNS:
                item[label] = points
            elif key in {"business", "workplace", "pay", "reply"}:
                item[label] = value if key != "reply" or entry else ""
            if entry or key != "penalty":
                evidence[row_id].append({
                    **common, "항목": label, "값": value,
                    "정보상태": entry.get("status", "확인된 사실" if entry else "미확인"),
                    "출처": entry.get("source", source), "확인일": entry.get("checked", verified_at) or verified_at,
                    "기준일": entry.get("as_of", ""), "점수": points, "비고": entry.get("note", ""),
                })
        ranking.append((zone, item, entity_id))

    def sort_key(record):
        zone, item, _ = record
        total = item["총점"] if item["총점"] is not None else -1
        commute = item["통근"] if item["통근"] is not None else -1
        return zone, -total, -item["확인률"] if zone == 0 else 0, -commute if zone == 0 else 0, item["row_id"]

    ranking.sort(key=sort_key)
    result, proof = [], []
    for rank, (zone, item, entity_id) in enumerate(ranking, 1):
        row_id = item["row_id"]
        item["순위"] = rank if zone == 0 else ""
        item["같은 회사 다른 공고"] = ", ".join(str(other) for other in entities.get(entity_id, []) if other != row_id)
        result.append(item)
        proof.extend(evidence[row_id])
    return (*RANK_COLUMNS, *original_columns.values()), result, proof


def write_pair(folder, stem, checked_date, columns, ranking, evidence):
    for version in range(1, sys.maxsize):
        suffix = "" if version == 1 else f"_{version}"
        paths = [folder / f"{prefix}_{stem}_{checked_date}{suffix}.csv" for prefix in ("순위", "근거")]
        created = []
        try:
            for path, fields, records in zip(paths, (columns, EVIDENCE_COLUMNS), (ranking, evidence)):
                with path.open("x", encoding="utf-8-sig", newline="") as file:
                    created.append(path)
                    writer = csv.writer(file)
                    writer.writerow([safe(field) for field in fields])
                    writer.writerows([safe(record.get(field, "")) for field in fields] for record in records)
        except BaseException as error:
            for path in created:
                path.unlink()
            if isinstance(error, FileExistsError):
                continue
            raise
        return paths


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    parser.add_argument("scratch", type=Path)
    parser.add_argument("judgments", type=Path)
    parser.add_argument("--date", required=True, type=date.fromisoformat)
    parser.add_argument("--out-dir", type=Path)
    parser.add_argument("--guro-estimate", action="store_true")
    parser.add_argument("--weights", type=Path)
    parser.add_argument("--notion-scope", required=True,
                        help="자료별 읽은 행/대상 행. 예: '취업 기준 15/15 · 프로젝트 4/4'")
    args = parser.parse_args()
    try:
        judgments = json.loads(args.judgments.read_text(encoding="utf-8"))
        weights = validate_weights(json.loads(args.weights.read_text(encoding="utf-8"))) if args.weights else None
        checked_date = args.date.isoformat()
        scope = notion_scope(args.notion_scope)
        columns, ranking, evidence = make_rows(args.csv, args.scratch, judgments, checked_date,
                                               args.guro_estimate, weights, scope)
        paths = write_pair(args.out_dir or args.csv.parent, args.csv.stem, checked_date, columns, ranking, evidence)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        parser.error(str(error))
    print(json.dumps(dict(ranking=str(paths[0]), evidence=str(paths[1]), rows=len(ranking),
                          zones=Counter(row["구간"] for row in ranking)), ensure_ascii=False))


if __name__ == "__main__":
    main()
