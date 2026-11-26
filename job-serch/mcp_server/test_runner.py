import hashlib
import tempfile
import unittest
from pathlib import Path
from runner import Runner, download, UploadError

class RunnerTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.data=b"<html>test</html>"
        self.runner=Runner(self.tmp.name, {"files.example.org"}, fetch=lambda *a:self.data)
        self.files=[{"file_id":"test1","download_url":"https://files.example.org/test","file_name":"test.html"}]
        self.scope="지원목록 1/1 · 취업 기준 1/1 · 프로젝트 1/1"

    def tearDown(self):
        self.runner.pool.shutdown(wait=True)
        self.tmp.cleanup()

    def test_exact_file_bytes_and_hash(self):
        result=self.runner.upload(self.files,["test"],self.scope)
        p=self.runner.path(result["run_id"])
        self.assertEqual((p/"page-001.html").read_bytes(),self.data)
        self.assertEqual(result["files"][0]["sha256"],hashlib.sha256(self.data).hexdigest())
        self.assertEqual(self.runner.status(result["run_id"])["status"],"uploaded")

    def test_duplicate_and_wrong_scope(self):
        with self.assertRaises(ValueError):
            self.runner.upload(self.files*2,["test"],self.scope)
        with self.assertRaises(Exception):
            self.runner.upload(self.files,[],self.scope)

    def test_tampered_input_blocks_start(self):
        result=self.runner.upload(self.files,["test"],self.scope)
        (self.runner.path(result["run_id"])/"page-001.html").write_bytes(b"changed")
        with self.assertRaises(ValueError):
            self.runner.enqueue(result["run_id"],"start")

    def test_finalize_and_output_before_start_blocked(self):
        result=self.runner.upload(self.files,["test"],self.scope)
        with self.assertRaises(ValueError):
            self.runner.enqueue(result["run_id"],"finalize",[])
        with self.assertRaises(ValueError):
            self.runner.outputs(result["run_id"],True)

    def test_unapproved_url_rejected_before_network(self):
        for url in ["http://files.example.org/x","https://127.0.0.1/x","https://other.example.org/x"]:
            with self.assertRaises(ValueError):
                download({"download_url":url},{"files.example.org"},100)

    def test_bare_file_id_has_actionable_error(self):
        with self.assertRaises(UploadError) as err:
            self.runner.upload(["file_123"], ["test"], self.scope)
        self.assertEqual(err.exception.code, "FILE_REFERENCE_NOT_RESOLVED")

    def test_scope_error_is_specific(self):
        with self.assertRaises(UploadError) as err:
            self.runner.upload(self.files, ["test"], "invalid")
        self.assertEqual(err.exception.code, "INVALID_NOTION_SCOPE")

    def test_missing_allowlist_reports_only_hostname(self):
        self.runner.hosts.clear()
        self.files[0]["download_url"] += "?secret=NEVER_EXPOSE"
        with self.assertRaises(UploadError) as err:
            self.runner.upload(self.files, ["test"], self.scope)
        self.assertEqual(err.exception.code, "FILE_HOST_NOT_APPROVED")
        self.assertEqual(err.exception.details, {"observed_host":"files.example.org"})
        self.assertNotIn("NEVER_EXPOSE", str(err.exception))
        self.assertEqual(list(Path(self.tmp.name).iterdir()), [])

    def test_bad_url_and_duplicate_error(self):
        self.files[0]["download_url"] = "https://user:secret@files.example.org/x"
        with self.assertRaises(UploadError) as err:
            self.runner.upload(self.files, ["test"], self.scope)
        self.assertEqual(err.exception.code, "INVALID_FILE_URL")
        self.assertNotIn("secret", str(err.exception))

    def test_path_traversal_rejected(self):
        with self.assertRaises(ValueError):
            self.runner.path("../secret")

    def test_diagnostics_and_log(self):
        result=self.runner.upload(self.files,["test"],self.scope)
        p=self.runner.path(result["run_id"])
        self.assertFalse(self.runner.execution_log(p.name)["available"])
        (p/"execution.log").write_text("HARNESS BLOCKED: row_id 2\nhttps://example.org/?secret=hidden\n",encoding="utf-8")
        result=self.runner.execution_log(p.name)
        self.assertIn("row_id 2",result["text"])
        self.assertNotIn("hidden",result["text"])
        self.assertIn("dependencies",self.runner.health())

    def test_pack_heading_preserves_id(self):
        import runpy
        import sys
        root=Path(__file__).resolve().parents[1]
        original=sys.path[:]
        try:
            ns=runpy.run_path(str(root/"rank-companies/scripts/pack_batches.py"))
            heading=ns["safe_heading"](2,"회사","전산 운영 담당자 채용")
            self.assertTrue(heading.startswith("### #2 "))
            self.assertIn("담당자 채용",heading)
            self.assertNotIn("010-1234-5678", ns["safe_heading"](2,"회사","담당자 010-1234-5678"))
        finally:
            sys.path[:]=original

    def test_pack_validator_rejects_duplicate(self):
        import runpy
        ns=runpy.run_path(str(self.runner.harness))
        p=Path(self.tmp.name)/"pack"
        p.mkdir()
        (p/"batches").mkdir()
        (p/"nonit_titles.md").write_text("### #2 회사",encoding="utf-8")
        (p/"unavailable.md").write_text("",encoding="utf-8")
        (p/"batches/batch_01.md").write_text("### #2 회사",encoding="utf-8")
        with self.assertRaises(ns["GateError"]):
            ns["packed"](p,{2:{"status":"ok"}})

    def test_repair_rejects_unverified_run(self):
        result=self.runner.upload(self.files,["test"],self.scope)
        with self.assertRaises(ValueError):
            self.runner.enqueue(result["run_id"],"repair_pack")

    def test_finalize_preflight_rejects_unverified_run(self):
        result=self.runner.upload(self.files,["test"],self.scope)
        with self.assertRaises(ValueError):
            self.runner.validate_judgments(result["run_id"],[])

    def test_finalize_invalid_judgments_not_queued(self):
        from unittest.mock import patch
        from runner import save
        result=self.runner.upload(self.files,["test"],self.scope)
        p=self.runner.path(result["run_id"])
        state=self.runner.state(p)
        state["status"]="awaiting_judgments"
        save(p/"state.json",state)
        errors=[{"row_id":6,"field":"evidence.decision.status","message":"확인된 사실 필요"}]
        with patch.object(self.runner,"validate_judgments",return_value={"valid":False,"errors":errors}), patch.object(self.runner.pool,"submit") as submit:
            with self.assertRaises(UploadError) as caught:
                self.runner.enqueue(p.name,"finalize",[])
            self.assertEqual(caught.exception.code,"INVALID_JUDGMENTS")
            self.assertEqual(caught.exception.details["errors"],errors)
            submit.assert_not_called()
        self.assertFalse((p/"judgments.json").exists())
        self.assertEqual(self.runner.state(p)["status"],"awaiting_judgments")

    def test_failed_finalize_accepts_corrected_judgments(self):
        from unittest.mock import patch
        from runner import save
        result=self.runner.upload(self.files,["test"],self.scope)
        p=self.runner.path(result["run_id"])
        state=self.runner.state(p)
        state.update(status="failed",phase="finalize")
        save(p/"state.json",state)
        save(p/"judgments.json",[{"row_id":6,"decision":"exclude"}])
        fixed=[{"row_id":6,"decision":"check"}]
        with patch.object(self.runner,"validate_judgments",return_value={"valid":True,"errors":[]}), patch.object(self.runner.pool,"submit") as submit:
            result=self.runner.enqueue(p.name,"finalize",fixed)
            self.assertEqual(result["status"],"queued")
            self.assertEqual(result["phase"],"finalize")
            submit.assert_called_once()
        self.assertEqual(len(list(p.glob("judgments-*.json"))),1)

    def test_begin_queues_once_and_resume_lists_run(self):
        from unittest.mock import patch
        with patch.object(self.runner.pool,"submit") as submit:
            result=self.runner.begin(self.files,["test"],self.scope,wait_seconds=0)
            self.assertEqual(result["status"],"queued")
            self.assertEqual(result["workflow"]["next_action"],"advance_pipeline")
            again=self.runner.advance(result["run_id"],wait_seconds=0)
            self.assertEqual(again["status"],"queued")
            submit.assert_called_once()
        self.assertEqual(self.runner.list_runs()[0]["run_id"],result["run_id"])

    def test_workflow_does_not_claim_delivery(self):
        for status in ("complete","partial"):
            w=self.runner.next_action({"status":status})
            self.assertEqual(w["next_action"],"download_and_verify")
            self.assertTrue(w["server_terminal"])
            self.assertFalse(w["delivery_verified"])
        self.assertEqual(self.runner.next_action({"status":"failed","harness":{"can_retry_finalize":True}})["next_action"],"review_and_submit_judgments")
        self.assertTrue(self.runner.next_action({"status":"failed"})["blocked"])

    def test_advance_returns_validation_errors_without_queue(self):
        from unittest.mock import patch
        from runner import save
        r=self.runner.upload(self.files,["test"],self.scope)
        p=self.runner.path(r["run_id"])
        state=self.runner.state(p)
        state["status"]="awaiting_judgments"
        save(p/"state.json",state)
        errors=[{"row_id":6,"field":"evidence.decision.status","message":"invalid"}]
        with patch.object(self.runner,"validate_judgments",return_value={"valid":False,"errors":errors}), patch.object(self.runner.pool,"submit") as submit:
            result=self.runner.advance(p.name,[],wait_seconds=0)
            self.assertEqual(result["validation"]["errors"],errors)
            submit.assert_not_called()

if __name__=="__main__":
    unittest.main()
