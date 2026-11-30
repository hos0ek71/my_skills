import json
from pathlib import Path
import tempfile
import unittest

from progress import collect_progress


class ProgressTest(unittest.TestCase):
    def test_progress_is_derived_from_real_posting_statuses(self):
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            (work/"postings.jsonl").write_text("".join(
                json.dumps({"row_id": n, "status": status, "text": "not exposed"})+"\n"
                for n, status in enumerate(("mixed","ok","image","fetch_failed"), 1)))
            stage = {"started": "2026-11-30T04:00:00Z", "status":"running"}
            p = collect_progress(work, 10, stage, running=True, now=1796011500)
            self.assertEqual((p["processed"], p["remaining"], p["text"], p["image_only"], p["failed"]), (4,6,2,1,1))
            self.assertTrue(p["process_running"])
            self.assertNotIn("not exposed", str(p))

    def test_heartbeat_can_be_alive_when_row_progress_is_stale(self):
        with tempfile.TemporaryDirectory() as temp:
            stage = {"started":"1970-01-01T00:00:01Z","status":"running"}
            progress = collect_progress(Path(temp), 20, stage, running=True, now=1000)
            self.assertTrue(progress["stalled"])
            self.assertIsNone(progress["eta_seconds"])

    def test_site_progress_and_eta_exclude_cached_rows(self):
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            (work/"collect-progress.json").write_text(json.dumps({
                "total": 20, "started": 100, "updated": 160, "statuses": {"ok": 10, "image": 2},
                "reused": 8, "site_total": {"saramin.co.kr": 12, "jobkorea.co.kr": 8},
                "site_processed": {"saramin.co.kr": 10, "jobkorea.co.kr": 2},
                "workers": {"jobkorea.co.kr": 1}, "company_done": 0, "phase": "postings",
            }))
            stage = {"started": "1970-01-01T00:01:40Z", "status": "running"}
            progress = collect_progress(work, 20, stage, running=True, now=160)
            self.assertEqual(progress["cache_reused"], 8)
            self.assertEqual(progress["processed_this_attempt"], 4)
            self.assertEqual(progress["rows_per_minute"], 4.0)
            self.assertEqual(progress["eta_seconds"], 120)
            self.assertEqual(progress["site_processed"], {"saramin.co.kr": 10, "jobkorea.co.kr": 2})
            self.assertEqual(progress["workers"], {"jobkorea.co.kr": 1})
