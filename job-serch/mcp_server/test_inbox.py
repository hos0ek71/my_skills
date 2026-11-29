import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from runner import Runner, UploadError


class InboxTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.inbox = root / "inputs"
        self.inbox.mkdir(mode=0o700)
        self.runner = Runner(root / "data", [], inbox=self.inbox, settle_seconds=0)
        self.addCleanup(self.runner.close)
        self.scope = "지원목록 0/0 · 취업 기준 1/1 · 프로젝트 1/1"

    def put(self, filename, data=b"<html>test</html>"):
        path = self.inbox / filename
        path.write_bytes(data)
        os.utime(path, (1, 1))
        return path

    def test_discover_empty_then_snapshot_and_no_duplicate_queue(self):
        self.assertEqual(self.runner.inbox_status()["status"], "empty")
        source = self.put("a.html")
        self.put("duplicate.htm")
        with patch.object(self.runner.pool, "submit") as submit:
            first = self.runner.begin_inbox([], self.scope, 0)
            again = self.runner.begin_inbox([], self.scope, 0)
            submit.assert_called_once()
        self.assertEqual(first["run_id"], again["run_id"])
        self.assertEqual(len(first["files"]), 1)
        source.write_bytes(b"new file")
        run = self.runner.path(first["run_id"])
        self.assertEqual((run / "page-001.html").read_bytes(), b"<html>test</html>")

    def test_symlink_hardlink_partial_not_silently_skipped(self):
        good = self.put("valid.html")
        (self.inbox / "bad.htm").symlink_to(good)
        (self.inbox / "download.html.part").touch()
        with self.assertRaises(UploadError) as caught:
            self.runner.begin_inbox([], self.scope, 0)
        self.assertEqual(caught.exception.code, "INBOX_UNSAFE_FILE")
        (self.inbox / "bad.htm").unlink()
        os.link(good, self.inbox / "bad.htm")
        with self.assertRaises(UploadError) as caught:
            self.runner.begin_inbox([], self.scope, 0)
        self.assertEqual(caught.exception.code, "INBOX_UNSAFE_FILE")
        (self.inbox / "bad.htm").unlink()
        with self.assertRaises(UploadError) as caught:
            self.runner.begin_inbox([], self.scope, 0)
        self.assertEqual(caught.exception.code, "INBOX_UNSETTLED")

    def test_new_input_during_pending_run_requires_explicit_selection(self):
        self.put("a.html")
        with patch.object(self.runner.pool, "submit"):
            self.runner.begin_inbox([], self.scope, 0)
            self.put("b.html", b"<html>new</html>")
            with self.assertRaises(UploadError) as caught:
                self.runner.begin_inbox([], self.scope, 0)
        self.assertEqual(caught.exception.code, "INBOX_AMBIGUOUS")

    def test_replay_preserves_parent_and_rejects_tampering(self):
        self.put("a.html")
        with patch.object(self.runner.pool, "submit"):
            first = self.runner.begin_inbox([], self.scope, 0)
            run = self.runner.path(first["run_id"])
            state = self.runner.state(run)
            state["status"] = "failed"
            from runner import save
            save(run / "state.json", state)
            saved = (run / "state.json").read_bytes()
            child = self.runner.replay(first["run_id"], 0)
            self.assertEqual(child["parent_run"], first["run_id"])
            self.assertEqual(child["run_id"], self.runner.replay(first["run_id"], 0)["run_id"])
            self.assertEqual(saved, (run / "state.json").read_bytes())
            (run / "page-001.html").write_text("tampered")
            with self.assertRaises(UploadError) as caught:
                self.runner.replay(first["run_id"], 0)
            self.assertEqual(caught.exception.code, "RUN_INPUT_INTEGRITY")

    def test_second_runner_cannot_share_the_same_data_root(self):
        with self.assertRaises(BlockingIOError):
            Runner(self.runner.root, [], inbox=self.inbox)

    def test_incomplete_notion_snapshot_does_not_queue(self):
        self.put("a.html")
        with self.assertRaises(UploadError) as caught:
            self.runner.begin_inbox([], "지원목록 0/0 · 취업 기준 1/2 · 프로젝트 1/1", 0)
        self.assertEqual(caught.exception.code, "INVALID_NOTION_SCOPE")
        self.assertEqual(self.runner.list_runs(), [])

    def test_empty_pipeline_over_real_harness_delivers_verified_files(self):
        self.put("empty.html", b"""<div id="default_list_wrap"><section class="list_recruiting">
        <div class="list_body"><p class="no_result">no results</p></div></section></div>""".replace(
            b"no results", "검색 결과가 없습니다.".encode()))
        result = self.runner.begin_inbox([], self.scope, 5)
        if result["status"] in {"queued", "running"}:
            result = self.runner.advance(result["run_id"], wait_seconds=5)
        self.assertEqual(result["status"], "complete")
        self.assertEqual(result["harness"]["result"]["total"], 0)
        self.assertEqual(len(result["result_files"]), 3)
        self.assertFalse(result["workflow"]["delivery_verified"])

    def test_judgment_drafts_survive_multiple_calls_and_validate_rows(self):
        self.put("a.html")
        with patch.object(self.runner.pool, "submit"):
            started = self.runner.begin_inbox([], self.scope, 0)
        run_id = started["run_id"]
        first = {"row_id": 1, "decision": "check", "summary": "Needs verification"}
        second = {"row_id": 2, "decision": "insufficient", "summary": "Body unavailable"}
        with patch.object(self.runner, "validate_judgments", return_value={"valid": True}) as validate:
            self.assertIsNone(self.runner.merge_judgments(run_id, [first], 2))
            self.assertIsNone(self.runner.merge_judgments(run_id, [first], 2))
            self.assertEqual(self.runner.merge_judgments(run_id, [second], 2), [first, second])
            validate.assert_called_with(run_id, [second], require_all=False)
