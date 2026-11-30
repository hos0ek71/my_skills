import csv
from collections import OrderedDict
from contextlib import closing
import hashlib
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from test_collector import load


class CollectionPerformanceTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.csv = self.root/"list.csv"
        self.work = self.root/"work"
        self.collector = load()

    def write(self, *urls):
        with self.csv.open("w", encoding="utf-8", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["번호", "회사명", "공고URL"])
            for index, url in enumerate(urls, 1):
                writer.writerow([index, "테스트", url])

    def test_independent_sites_overlap_and_input_order_is_preserved(self):
        c = self.collector
        self.write(c.MAIN.format(id=1), "https://www.jobkorea.co.kr/Recruit/GI_Read/2",
                   c.MAIN.format(id=3))
        entered = threading.Barrier(2)
        hits = []

        def fetch(url, _delay):
            hits.append(url)
            if len(hits) <= 2:
                entered.wait(timeout=2)
            return {"ok":True,"code":200,"error":"", "final":url, "text":
                    '<div id="detail-content">업무 내용</div>'}

        with patch.object(c, "fetch", side_effect=fetch):
            c.collect(self.csv, self.work, workers=2)
        records = [json.loads(line) for line in (self.work/"postings.jsonl").read_bytes().splitlines()]
        self.assertEqual([(r["row_id"], r["posting_id"]) for r in records], [(1, "1"), (2, "2"), (3, "3")])

    def test_checkpoint_resumes_without_final_jsonl(self):
        c = self.collector
        self.write(c.MAIN.format(id=1), c.MAIN.format(id=2))
        def success(url, delay):
            return dict(ok=True, code=200, error="", text="<p>상세 업무</p>", final=url)
        with patch.object(c, "fetch", side_effect=[success(c.DETAIL.format(id=1), 0), RuntimeError("interrupted")]):
            with self.assertRaises(RuntimeError):
                c.collect(self.csv, self.work, workers=1)
        self.assertFalse((self.work/"postings.jsonl").exists())
        with patch.object(c, "fetch", side_effect=success) as network:
            summary = c.collect(self.csv, self.work, workers=1)
        network.assert_called_once_with(c.DETAIL.format(id=2), 2.0)
        self.assertEqual(summary["statuses"], {"ok":2})

    def test_homepage_ttl_and_hostname_aliases(self):
        c = self.collector
        self.assertEqual(c.rate_key("m.jobkorea.co.kr"), c.rate_key("www.jobkorea.co.kr"))
        self.assertEqual(c.rate_key("jumpit.saramin.co.kr"), c.rate_key("www.saramin.co.kr"))
        urls=[]
        def get(url, *_args):
            urls.append(url)
            return dict(ok=True, code=200, error="", final=url, text="<title>test</title>")
        with patch.object(c.time, "monotonic", side_effect=[0,1,901]):
            for _ in range(3):
                if not urls:
                    cache=OrderedDict()
                c.homepage_evidence(get, cache, "https://company.example.org", lambda: None)
        self.assertEqual(len(urls), 2)

    def test_retry_after_429_stops_aliases_and_keeps_other_site_running(self):
        c = self.collector
        self.write("https://www.jobkorea.co.kr/Recruit/GI_Read/1",
                   "https://m.jobkorea.co.kr/Recruit/GI_Read/2", c.MAIN.format(id=3))
        calls = []
        def fetch(url, _sleep):
            calls.append(url)
            if "jobkorea" in url:
                return dict(ok=False,code=429,error="HTTP 429",text="",final=url,retry_after=600)
            return dict(ok=True,code=200,error="",text="<p>업무</p>",final=url)
        with patch.object(c, "fetch", side_effect=fetch):
            summary = c.collect(self.csv, self.work)
        self.assertEqual(summary["statuses"], {"blocked":1,"fetch_failed":1,"ok":1})
        self.assertEqual(sum("jobkorea" in url for url in calls), 1)
        self.assertEqual(json.loads((self.work/"blocked_hosts.json").read_text()), ["jobkorea.co.kr"])

    def test_journal_checksum_detects_tampering(self):
        import sqlite3
        c = self.collector
        self.write(c.MAIN.format(id=1))
        def fetch(url, _sleep):
            return dict(ok=True,code=200,error="",text="<p>업무</p>",final=url)
        with patch.object(c, "fetch", side_effect=fetch):
            c.collect(self.csv, self.work)
        with closing(sqlite3.connect(self.work/"collector.sqlite")) as db, db:
            db.execute("UPDATE postings SET data=x'7b7d'")
        with patch.object(c, "fetch", side_effect=AssertionError("no network expected")):
            with self.assertRaisesRegex(ValueError, "checksum"):
                c.collect(self.csv, self.work)

    def test_legacy_unicode_jsonl_read_and_ambiguous_role_audit(self):
        c = self.collector
        self.write(c.MAIN.format(id=1))
        def fetch(url, _sleep):
            return dict(ok=True,code=200,error="",text="<p>운영\u2028ERP / MES</p>",final=url)
        with patch.object(c, "fetch", side_effect=fetch):
            c.collect(self.csv, self.work)
        self.assertIn("ERP", c.load_run(self.csv, self.work)[4][1]["text"])
        audit = json.loads((self.work/"list-review.jsonl").read_text())
        self.assertEqual((audit["row_id"],audit["status"]), (1,"needs_detail"))

    def test_alias_rate_limit_uses_real_monotonic_budget(self):
        c = self.collector
        now = 100.0
        waited = []

        def sleep(seconds):
            nonlocal now
            waited.append(seconds)
            now += seconds

        with patch.object(c.time, "monotonic", side_effect=lambda: now), patch.object(c.time, "sleep", side_effect=sleep):
            c.polite("www.jobkorea.co.kr", 0.1)
            c.polite("m.jobkorea.co.kr", 0.1)
            c.polite("www.saramin.co.kr", 0.1)
        self.assertEqual(waited, [2.0])


    def test_selected_company_research_is_bound_to_verified_collect_artifact(self):
        c = self.collector
        self.write(c.MAIN.format(id=1), c.MAIN.format(id=2))

        def fetch(url, _delay):
            return dict(ok=True, code=200, error="", final=url, text="<p>일반 공고 상세</p>")

        with patch.object(c, "fetch", side_effect=fetch):
            c.collect(self.csv, self.work, workers=1)
        export = self.work/"postings.jsonl"
        original = export.read_bytes()
        manifest = {"steps": {"collect": {"status": "verified", "exit_code": 0, "artifacts": {
            str(export.resolve()): hashlib.sha256(original).hexdigest()
        }}}}
        (self.work/"manifest.json").write_text(json.dumps(manifest))
        args = ["collector", str(self.csv), "--out", str(self.work), "--companies-only", "--rows", "2"]
        with patch("sys.argv", args), patch.object(c, "fetch", side_effect=fetch) as network:
            c.main()
            network.assert_called_once_with(c.MAIN.format(id=2), 2.0)

        result = json.loads((self.work/"company-research"/"companies.jsonl").read_text())
        self.assertEqual(result["key"], "saramin:2")
        self.assertEqual(export.read_bytes(), original)
        self.assertEqual((self.work/"companies.jsonl").read_bytes(), b"")

        other_args = args[:-1] + ["1"]
        with patch("sys.argv", other_args), patch.object(c, "fetch", side_effect=fetch) as network:
            c.main()
            network.assert_called_once_with(c.MAIN.format(id=1), 2.0)
        evidence = self.work/"company-research"/"companies.jsonl"
        with evidence.open(encoding="utf-8") as stream:
            self.assertEqual({json.loads(line)["key"] for line in stream}, {"saramin:1", "saramin:2"})

        export.write_bytes(original + b"\n")
        with patch("sys.argv", args), patch.object(c, "fetch") as network:
            with self.assertRaises(SystemExit):
                c.main()
            network.assert_not_called()
