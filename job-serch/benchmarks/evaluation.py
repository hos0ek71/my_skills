#!/usr/bin/env python3
"""Compare legacy and leased evaluation with deterministic, non-AI fixtures."""
import argparse
import json
from pathlib import Path
import resource
import sys
import tempfile
import time

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mcp_server"))

from judgment_schema import contract
from runner import HARNESS, Runner

SCOPE = "지원목록 0/0 · 취업 기준 1/1 · 프로젝트 1/1"
REVISION = "b"*64


def harness_stub(root):
    path = root/"offline.py"
    path.write_text(f"""
import runpy, subprocess, sys
from pathlib import Path
ns = runpy.run_path({str(HARNESS)!r})
real = subprocess.run
def isolated(argv, **kwargs):
    if str(ns['COLLECT']) not in argv:
        return real(argv, **kwargs)
    collector = runpy.run_path(str(ns['COLLECT']))['collect']
    def fixture(url, _delay):
        i = int(url.split('/')[-1])
        text = '<div id="detail-content"><h2>업무와 조건</h2>' + (
            '<p>백엔드 운영과 API 개발. QA팀과 로깅, 장애 분석, 배포 검증. 학사 및 실무 경험.</p>' * (8+i%12)) + '</div>'
        return {{"ok":True,"code":200,"error":"","text":text,"final":url}}
    collector.__globals__['fetch'] = fixture
    collector(Path(argv[3]), Path(argv[argv.index('--out')+1]))
    return subprocess.CompletedProcess(argv, 0, "", "")
if __name__ == "__main__":
    subprocess.run = isolated
    ns['main']()
else:
    globals().update({{k:v for k,v in ns.items() if not k.startswith("__")}})
""", encoding="utf-8")
    return path


def input_html(total):
    return "".join('<script type="application/ld+json">'+json.dumps({
        "@type":"JobPosting", "title":"개발 / QA", "identifier":{"value":str(i+1)},
        "hiringOrganization":{"name":f"Fixture {i+1}"}, "url":f"https://www.jobkorea.co.kr/Recruit/GI_Read/{i+1}"
    })+"</script>" for i in range(total)).encode()


def fixture_decision(i):
    role = "백엔드 운영 테스트의 판정 데이터"
    kind = ("pass", "check", "far", "exclude")[i % 4]
    evidence = {"job": {"value":role,"source":"fixture detail","score":4},
                "fit": {"value":"프로젝트 조건 fixture","source":"fixture criteria","score":4}}
    if kind in {"far","exclude"}:
        evidence = {}
    if kind != "pass":
        evidence["decision"] = {"value":"판정 근거 fixture","source":"fixture detail","status":"확인된 사실"}
    return {"row_id":i,"decision":kind,"summary":role,"evidence":evidence}


def run_fixture(total, mode):
    calls, input_bytes, accepted, batches = 0, 0, set(), []
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        runner = Runner(root/"data", [], harness=harness_stub(root))
        try:
            run = runner.store_inputs([("fixture.html",input_html(total))],[],SCOPE,
                                      notion_revision=REVISION)["run_id"]
            started = runner.advance(run, wait_seconds=10)
            assert started["status"] == "awaiting_judgments"
            assert started["harness"]["listing_rows"] == total
            t0 = time.perf_counter()
            if mode == "legacy":
                # Existing client must enumerate files, traverse offsets, then manage row IDs.
                files = runner.outputs(run)
                calls += 1
                for entry in files:
                    offset = 0
                    while offset is not None:
                        page = runner.read(run, entry["name"], offset)
                        offset = page["next_offset"]
                        input_bytes += len(json.dumps(page,ensure_ascii=False).encode())
                        calls += 1
                for chunk in range(1,total+1,15):
                    rows = list(range(chunk,min(total+1,chunk+15)))
                    runner.advance(run, judgments=[fixture_decision(i) for i in rows], wait_seconds=0,
                                   merge_judgments=True, notion_revision=REVISION)
                    batches.append(len(rows))
                    calls += 1
                    accepted.update(rows)
            else:
                input_bytes += len(json.dumps(contract(), ensure_ascii=False).encode())
                calls += 1
                while len(accepted) < total:
                    lease = runner.next_review_batch(run, REVISION)
                    calls += 1
                    input_bytes += len(json.dumps(lease,ensure_ascii=False).encode())
                    rows = [p["row_id"] for p in lease["postings"]]
                    assert not accepted.intersection(rows)
                    for posting in lease["postings"]:
                        offset = posting.get("next_offset")
                        while offset is not None:
                            part = runner.next_review_batch(run, REVISION,batch=lease["batch_id"],token=lease["lease_id"],
                                                            row_id=posting["row_id"],offset=offset)
                            offset = part["next_offset"]
                            calls += 1
                            input_bytes += len(json.dumps(part,ensure_ascii=False).encode())
                    result = runner.submit_review_batch(run,REVISION,lease["batch_id"],lease["lease_id"],
                                                        [fixture_decision(i) for i in rows])
                    assert not result["errors"], result["errors"]
                    accepted.update(result["saved_row_ids"])
                    calls += 1
                    batches.append(len(rows))
            done = runner.advance(run, wait_seconds=10)
            assert done["status"] == "complete", done["status"]
            files = runner.outputs(run, final=True)
            stats = {"mode":mode,"rows":total,"evaluation_calls":calls,
                     "evidence_and_schema_bytes":input_bytes,"mean_batch":total/len(batches),
                     "omitted_rows":total-len(accepted),"cold_seconds":time.perf_counter()-t0,
                     "maxrss_raw":resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                     "csv_sha256":{entry["name"]:entry["sha256"] for entry in files if entry["name"].endswith(".csv")}}
            assert len(stats["csv_sha256"]) == 2
            print(json.dumps(stats,ensure_ascii=False))
        finally:
            runner.close()


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--rows",type=int,choices=(10,100,772),required=True)
    args.add_argument("--mode",choices=("legacy","leased"),required=True)
    parsed = args.parse_args()
    run_fixture(parsed.rows,parsed.mode)
