"""Contract and pipeline tests. Network requests are always mocked or avoided."""
import argparse
import csv
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock


SCRIPT = Path(__file__).resolve().parents[1] / "run.py"
spec = importlib.util.spec_from_file_location("job_harness", SCRIPT)
harness = importlib.util.module_from_spec(spec)
spec.loader.exec_module(harness)


class HarnessContractTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)

    def make_csv(self, names=("하나기업", "두기업")):
        file = self.dir / "채용공고.csv"
        with file.open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=harness.COLUMNS)
            writer.writeheader()
            for i, name in enumerate(names, 1):
                writer.writerow({"번호": i, "기업명": name, "공고명": "전산 운영",
                                 "공고ID": i, "공고URL": f"https://www.jobkorea.co.kr/Recruit/GI_Read/{i}"})
        return file

    def fake_collection(self, csv_path, statuses=("fetch_failed", "fetch_failed")):
        rows = harness.listing(csv_path)
        key = harness.digest(csv_path)
        posts = []
        for i, status in enumerate(statuses, 1):
            posts.append({"schema": 2, "key": f"{key}:{i}", "row_id": i,
                          "status": status, "platform": "jobkorea",
                          "posting_id": str(i), "source_url":
                          f"https://www.jobkorea.co.kr/Recruit/GI_Read/{i}",
                          "text": "본문 확인" if status == "ok" else "",
                          "error": ""})
        (self.dir / "postings.jsonl").write_text(
            "".join(json.dumps(p, ensure_ascii=False) + "\n" for p in posts), encoding="utf-8")
        counts = {s: statuses.count(s) for s in set(statuses)}
        harness.save_json(self.dir / "summary.json",
                          {"input_rows": len(rows), "selected_rows": len(rows),
                           "postings": len(rows), "statuses": counts})
        return posts

    def test_scope_requires_real_counts(self):
        self.assertEqual(
            harness.check_scope("지원목록 2/2 · 취업 기준 15/15 · 프로젝트 4/4", 2),
            "지원목록 2/2 · 취업 기준 15/15 · 프로젝트 4/4")
        with self.assertRaises(harness.GateError):
            harness.check_scope("지원목록 1/2 · 취업 기준 15/15 · 프로젝트 4/4", 2)
        with self.assertRaises(harness.GateError):
            harness.check_scope("지원목록 2/2", 2)

    def test_listing_rejects_missing_rows(self):
        path = self.make_csv()
        self.assertEqual(len(harness.listing(path)), 2)
        with path.open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=harness.COLUMNS)
            writer.writeheader()
        with self.assertRaises(harness.GateError):
            harness.listing(path)

    def test_collect_rejects_incomplete_statuses(self):
        path = self.make_csv()
        self.fake_collection(path)
        posts, _ = harness.collected(self.dir, harness.listing(path))
        self.assertEqual(len(posts), 2)
        self.fake_collection(path, ("ok", "not_collected"))
        with self.assertRaises(harness.GateError):
            harness.collected(self.dir, harness.listing(path))

    def test_collect_rejects_skipped_row_and_stale_csv(self):
        path = self.make_csv()
        self.fake_collection(path)
        file = self.dir / "postings.jsonl"
        file.write_text(file.read_text(encoding="utf-8").splitlines()[0] + "\n",
                        encoding="utf-8")
        with self.assertRaises(harness.GateError):
            harness.collected(self.dir, harness.listing(path))
        self.fake_collection(path)
        data = path.read_bytes()
        path.write_bytes(data.replace(b"unused-needle", b"changed"))  # no-op here
        # Alter a CSV cell; stale collector hashes must be refused
        path.write_bytes(path.read_bytes() + b"\n")
        with self.assertRaises(harness.GateError):
            harness.collected(self.dir, harness.listing(path))

    def test_judgments_cannot_skip_or_score_unreadable(self):
        path = self.make_csv()
        self.fake_collection(path)
        posts, _ = harness.collected(self.dir, harness.listing(path))
        decisions = self.dir / "판정.json"
        harness.save_json(decisions, [{"row_id": 1, "decision": "insufficient",
                                       "summary": "본문 미확인"}])
        with self.assertRaises(harness.GateError):
            harness.verify_judgments(decisions, posts)
        harness.save_json(decisions, [
            {"row_id": 1, "decision": "pass", "summary": "추측"},
            {"row_id": 2, "decision": "insufficient", "summary": "본문 미확인"},
        ])
        with self.assertRaises(harness.GateError):
            harness.verify_judgments(decisions, posts)
        harness.save_json(decisions, [
            {"row_id": 1, "decision": "insufficient", "summary": "본문 미확인"},
            {"row_id": 2, "decision": "insufficient", "summary": "본문 미확인"},
        ])
        self.assertEqual(len(harness.verify_judgments(decisions, posts)), 2)

    def test_pack_cannot_skip_any_row(self):
        path = self.make_csv()
        self.fake_collection(path)
        posts, _ = harness.collected(self.dir, harness.listing(path))
        (self.dir / "nonit_titles.md").write_text("", encoding="utf-8")
        (self.dir / "unavailable.md").write_text("### #1 하나기업 | 전산 운영", encoding="utf-8")
        (self.dir / "batches").mkdir()
        with self.assertRaises(harness.GateError):
            harness.packed(self.dir, posts)

    def test_tampered_artifact_rejected(self):
        path = self.make_csv()
        saved = harness.artifact_hashes([path])
        self.assertIsNone(harness.verify_hashes(saved, "test"))
        path.write_text("changed", encoding="utf-8")
        with self.assertRaises(harness.GateError):
            harness.verify_hashes(saved, "test")


class HarnessIntegrationTest(unittest.TestCase):
    """Runs real build/extract/pack/output scripts. Only network collect is simulated."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)
        self.html = self.dir / "saved.html"
        data = [
            {"@type": "JobPosting", "hiringOrganization": {"name": "기지원"},
             "title": "백엔드", "identifier": {"value": "101"},
             "url": "https://www.jobkorea.co.kr/Recruit/GI_Read/101"},
            {"@type": "JobPosting", "hiringOrganization": {"name": "신규기업"},
             "title": "운영 엔지니어", "identifier": {"value": "102"},
             "url": "https://www.jobkorea.co.kr/Recruit/GI_Read/102"},
        ]
        self.html.write_text(
            '<script type="application/ld+json">' + json.dumps(data, ensure_ascii=False)
            + "</script>", encoding="utf-8")
        self.applied = self.dir / "applied.json"
        harness.save_json(self.applied, ["기지원"])
        self.work = self.dir / "run"

    def start_args(self):
        return argparse.Namespace(out=self.work, html=[self.html],
                                  applied=self.applied,
                                  notion_scope="지원목록 1/1 · 취업 기준 15/15 · 프로젝트 4/4",
                                  sleep=2.0, resume=False)

    def fake_network_collector(self):
        real_run = subprocess.run

        def runner(argv, **kwargs):
            if str(harness.COLLECT) not in argv:
                return real_run(argv, **kwargs)
            csv_path = self.work / "채용공고.csv"
            rows = harness.listing(csv_path)
            posts = []
            for i in range(1, len(rows) + 1):
                posts.append({"schema": 2, "key": f"{harness.digest(csv_path)}:{i}",
                              "row_id": i, "status": "fetch_failed",
                              "platform": "jobkorea", "posting_id": rows[i - 1]["공고ID"],
                              "source_url": rows[i - 1]["공고URL"], "text": "",
                              "error": "simulated network error"})
            (self.work / "postings.jsonl").write_text(
                "".join(json.dumps(p, ensure_ascii=False) + "\n" for p in posts),
                encoding="utf-8")
            (self.work / "companies.jsonl").write_text("", encoding="utf-8")
            harness.save_json(self.work / "summary.json",
                              {"input_rows": len(rows), "selected_rows": len(rows),
                               "postings": len(rows), "statuses": {"fetch_failed": len(rows)}})
            return subprocess.CompletedProcess(argv, 0, stdout="simulated offline collection\n", stderr="")
        return runner

    def test_incremental_validation_reports_invalid_rows_before_finalization(self):
        with mock.patch.object(harness.subprocess, "run", side_effect=self.fake_network_collector()):
            harness.start(self.start_args())
        manifest = harness.read_json(self.work / "manifest.json")
        self.assertEqual(harness.validate_finalization(self.work, manifest, [], "2026-11-21",
                                                       require_all=False), [])
        missing = harness.validate_finalization(self.work, manifest, [], "2026-11-21")
        self.assertEqual(missing[0]["row_id"], 1)
        errors = harness.validate_finalization(self.work, manifest,
                  [{"row_id": 1, "decision": "pass", "summary": "unsupported"}], "2026-11-21",
                  require_all=False)
        self.assertEqual(errors[0]["row_id"], 1)

    def test_failed_collect_resumes_without_rebuilding_and_checks_checkpoint_hash(self):
        real_run = subprocess.run

        def interrupted(argv, **kwargs):
            if str(harness.COLLECT) not in argv:
                return real_run(argv, **kwargs)
            (self.work / "postings.jsonl").write_text('{"key":"checkpoint"}\n', encoding="utf-8")
            return subprocess.CompletedProcess(argv, 1, stdout="", stderr="simulated interruption")

        with mock.patch.object(harness.subprocess, "run", side_effect=interrupted):
            with self.assertRaises(harness.GateError):
                harness.start(self.start_args())
        manifest = harness.read_json(self.work / "manifest.json")
        build = manifest["steps"]["build"]
        self.assertTrue(manifest["steps"]["collect"]["checkpoints"])
        cache = self.work / "postings.jsonl"
        previous = cache.read_bytes()
        cache.write_text("tampered", encoding="utf-8")
        args = self.start_args()
        args.resume = True
        with self.assertRaises(harness.GateError):
            harness.start(args)
        cache.write_bytes(previous)
        with mock.patch.object(harness.subprocess, "run", side_effect=self.fake_network_collector()):
            harness.start(args)
        resumed = harness.read_json(self.work / "manifest.json")
        self.assertEqual(resumed["steps"]["build"], build)
        self.assertEqual(resumed["recovery"][0]["stage"], "collect")

    def test_full_pipeline_partial_and_no_fabricated_rank(self):
        with mock.patch.object(harness.subprocess, "run",
                               side_effect=self.fake_network_collector()):
            harness.start(self.start_args())
            manifest = harness.read_json(self.work / "manifest.json")
            self.assertEqual(manifest["status"], "awaiting_judgments")
            for stage in ("build", "collect", "pack"):
                self.assertEqual(manifest["steps"][stage]["status"], "verified")
            self.assertEqual(manifest["listing_rows"], 1)
            judgments = self.dir / "판정.json"
            harness.save_json(judgments, [{
                "row_id": 1, "decision": "insufficient",
                "summary": "네트워크 오류로 본문을 읽지 못했음",
            }])
            harness.finalize(argparse.Namespace(
                out=self.work, judgments=judgments, date=__import__("datetime").date(2026, 11, 21),
                guro_estimate=False, weights=None))
        final_state = harness.read_json(self.work / "manifest.json")
        self.assertEqual(final_state["status"], "partial")
        self.assertEqual(final_state["result"]["ranked"], 0)
        self.assertEqual(final_state["result"]["total"], 1)

    def test_skip_pack_must_block_finalization(self):
        with mock.patch.object(harness.subprocess, "run",
                               side_effect=self.fake_network_collector()):
            harness.start(self.start_args())
        state = harness.read_json(self.work / "manifest.json")
        del state["steps"]["pack"]
        harness.save_json(self.work / "manifest.json", state)
        judgments = self.dir / "판정.json"
        harness.save_json(judgments, [{
            "row_id": 1, "decision": "insufficient", "summary": "본문 미수집",
        }])
        with self.assertRaises(harness.GateError):
            harness.finalize(argparse.Namespace(
                out=self.work, judgments=judgments, date=__import__("datetime").date(2026, 11, 21),
                guro_estimate=False, weights=None))


if __name__ == "__main__":
    unittest.main()
