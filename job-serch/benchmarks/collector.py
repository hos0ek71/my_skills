"""Offline synthetic HTML benchmark. Run each revision in a separate process."""
import argparse
from collections import Counter
import hashlib
import importlib.util
import json
from pathlib import Path
import resource
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve()
DEFAULT = HERE.parents[1] / "rank-companies/scripts/collect_postings.py"


def sample(n):
    platform = "saramin" if n % 5 else "jobkorea"
    url = (f"https://www.saramin.co.kr/zf_user/jobs/relay/view?rec_idx={n}"
           if platform == "saramin" else f"https://www.jobkorea.co.kr/Recruit/GI_Read/{n}")
    return {"@type":"JobPosting", "identifier":{"value":str(n)}, "title":"시스템 운영",
            "hiringOrganization":{"name":f"테스트 {n}"}, "url":url}


def benchmark(path, n, mode, workers=2):
    spec = importlib.util.spec_from_file_location("benchmark_collector", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    counts, writes, samples = Counter(), Counter(), []
    root = path.parents[2]
    actual = module.atomic_jsonl

    def atomic(output, records):
        records = list(records)
        writes["rows"] += len(records)
        writes["files"] += 1
        actual(output, records)
        writes["bytes"] += output.stat().st_size

    def fetch(url, delay, **kwargs):
        start = time.perf_counter()
        if "fixture.invalid" in url:
            kind = "homepage"
        elif "view?rec_idx" in url:
            kind = "company_main"
        elif "Ifrm" in url:
            kind = "iframe"
        else:
            kind = "posting"
        from urllib.parse import urlsplit
        counts[(urlsplit(url).hostname, kind)] += 1
        time.sleep(.002)
        if kind == "company_main":
            text = '<dt>홈페이지</dt><dd><a href="https://fixture.invalid/">홈페이지</a></dd>'
        elif kind == "posting" and "/Recruit/GI_Read/" in url:
            text = '<iframe src="/Recruit/GI_Read_Comt_Ifrm?Gno='+url.rsplit("/",1)[-1]+'"></iframe>'
        else:
            text = '<div id="detail-content">'+("담당 업무 시스템 운영과 테스트 "*65)+"</div>"
        samples.append((time.perf_counter()-start)*1000)
        return dict(ok=True,code=200,error="",text=text,final=url)

    module.fetch, module.atomic_jsonl = fetch, atomic
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        html, applied, listing = (work / name for name in ("saved.html","applied.json","listing.csv"))
        html.write_text('<script type="application/ld+json">'+json.dumps([sample(i) for i in range(1,n+1)])+'</script>')
        applied.write_text("[]")
        subprocess.run([sys.executable, str(root/"new-job-list-csv/scripts/build.py"),
                        "--latest", str(html), "--applied", str(applied), "--output", str(listing),
                        "--skills-dir", str(root), "--report", str(work/"input-report.json")],
                       stdout=subprocess.DEVNULL, check=True)
        cpu = time.process_time()
        start = time.perf_counter()
        kwargs = {} if mode == "baseline" else {"company_mode":"full" if mode=="full" else "deferred",
                                                      "workers":workers,"detailed_profile":True}
        summary = module.collect(listing, work, **kwargs)
        wall, cpu = time.perf_counter()-start, time.process_time()-cpu
        post = work/"postings.jsonl"
        profile = work/"collect-profile.json"
        records_profile = json.loads(profile.read_text()) if profile.is_file() else {}
        if records_profile:
            writes.update(records_profile["storage"])
        counts_hosts = Counter()
        for (host, _), value in counts.items():
            counts_hosts[host] += value
        samples.sort()
        subprocess.run([sys.executable,str(root/"rank-companies/scripts/pack_batches.py"),str(listing),str(work)],
                       check=True,stdout=subprocess.DEVNULL)
        judgments=work/"judgments.json"
        judgments.write_text(json.dumps([{"row_id":i,"decision":"insufficient","summary":"fixture"}
                                          for i in range(1,n+1)]))
        subprocess.run([sys.executable,str(root/"rank-companies/scripts/build_outputs.py"),str(listing),str(work),
                        str(judgments),"--date","2026-11-30","--notion-scope","취업 기준 1/1 · 프로젝트 1/1"],
                       check=True,stdout=subprocess.DEVNULL)
        csv_hashes = [hashlib.sha256(next(work.glob(f"{prefix}_*.csv")).read_bytes()).hexdigest()
                      for prefix in ("순위","근거")]
        return {"n": n, "mode": mode, "wall_s": wall, "cpu_s": cpu, "http": sum(counts.values()),
                "homepages":sum(v for (_,k),v in counts.items() if k=="homepage"),
                "requests_by_host":dict(counts_hosts), "statuses":summary["statuses"],
                "model_paced_serial_s": 2*sum(max(0,c-1) for c in counts_hosts.values()),
                "model_paced_site_max_s": 2*max(max(0,c-1) for c in counts_hosts.values()),
                "p95_fixture_ms": samples[int((len(samples)-1)*.95)], "jsonl_sha256":hashlib.sha256(post.read_bytes()).hexdigest(),
                "csv_sha256":csv_hashes, "storage":dict(writes), "maxrss_raw":resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                "rows_omitted": n-summary["postings"],
                "cache_hits": records_profile.get("counts", {}).get("homepage_cache_hits", 0)}


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--collector",type=Path,default=DEFAULT)
    parser.add_argument("--mode",choices=("baseline","deferred","full"),default="deferred")
    parser.add_argument("--rows",type=int,default=772)
    parser.add_argument("--workers",type=int,choices=(1,2),default=2)
    args=parser.parse_args()
    print(json.dumps(benchmark(args.collector.resolve(),args.rows,args.mode,args.workers)))
