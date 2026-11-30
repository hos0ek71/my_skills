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
