import hashlib
import tempfile
import unittest
from unittest.mock import patch, MagicMock
import socket
from pathlib import Path
from runner import Runner, download, UploadError, approved_file_host, PinnedHTTPSConnection
from stage_inputs import stage_files, load_staged, StageError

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

    def make_stage(self):
        original = Path(self.tmp.name) / "original.html"
        original.write_bytes(self.data)
        return stage_files(self.runner.root, [original])

    def test_local_snapshot_no_network_and_idempotent(self):
        batch = self.make_stage()
        original = Path(self.tmp.name) / "original.html"
        original.write_bytes(b"changed after staging")
        with patch.object(self.runner, "fetch", side_effect=AssertionError("network forbidden")), patch("runner.socket.getaddrinfo") as dns, patch.object(self.runner.pool, "submit") as submit:
            result = self.runner.begin_local(batch["batch_id"], ["test"], self.scope, 0)
            self.assertEqual(result["status"], "queued")
            again = self.runner.begin_local(batch["batch_id"], ["test"], self.scope, 0)
            self.assertEqual(again["run_id"], result["run_id"])
            submit.assert_called_once()
            dns.assert_not_called()
        p = self.runner.path(result["run_id"])
        self.assertEqual((p / "page-001.html").read_bytes(), self.data)
        self.assertEqual(self.runner.state(p)["files"][0]["sha256"], batch["files"][0]["sha256"])
        with self.assertRaises(UploadError) as err:
            self.runner.upload_staged(batch["batch_id"], ["other"], self.scope)
        self.assertEqual(err.exception.code, "STAGED_BATCH_ALREADY_USED")

    def test_local_stage_rejects_path_symlink_tampering_and_expiry(self):
        import json
        from stage_inputs import TTL
        batch = self.make_stage()
        p = self.runner.root / "staged" / batch["batch_id"]
        with self.assertRaises(UploadError):
            self.runner.upload_staged("/etc/passwd", ["test"], self.scope)
        target = p / "page-001.html"
        target.write_bytes(b"tampered")
        with self.assertRaises(UploadError):
            self.runner.upload_staged(batch["batch_id"], ["test"], self.scope)
        target.unlink()
        target.symlink_to(Path(self.tmp.name) / "original.html")
        with self.assertRaises(UploadError):
            self.runner.upload_staged(batch["batch_id"], ["test"], self.scope)
        target.unlink()
        target.write_bytes(self.data)
        target.chmod(0o600)
        m = json.loads((p / "manifest.json").read_text())
        m["created_at"] -= TTL + 10
        (p / "manifest.json").write_text(json.dumps(m))
        with self.assertRaises(UploadError):
            self.runner.upload_staged(batch["batch_id"], ["test"], self.scope)
        self.assertEqual(self.runner.list_runs(), [])

    def test_stage_rejects_invalid_source(self):
        p = Path(self.tmp.name) / "link.html"
        p.symlink_to("/etc/passwd")
        with self.assertRaises((StageError, OSError)):
            stage_files(self.runner.root, [p])
        with self.assertRaises(StageError):
            stage_files(self.runner.root, [Path(self.tmp.name) / "not.txt"])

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

    def test_default_chatgpt_hosts_and_exact_override(self):
        self.runner.hosts.clear()
        for host in ("files.oaiusercontent.com", "sdmntpreastus3.oaiusercontent.com", "sdmntanotherregion2.oaiusercontent.com"):
            self.files[0]["download_url"] = "https://" + host + "/x"
            self.assertEqual(approved_file_host(self.files[0], set()), host)
            self.assertEqual(self.runner.upload(self.files, ["test"], self.scope)["status"], "uploaded")
        self.assertTrue(self.runner.health()["file_hosts_configured"])
        self.assertEqual(self.runner.health()["file_host_policy"], "chatgpt-default")
        with self.assertRaises(UploadError):
            approved_file_host(self.files[0], {"files.example.org"})
        for host in ("oaiusercontent.com", "evil.oaiusercontent.com", "sdmnt1.oaiusercontent.com.evil.org",
                     "sdmnt1.oaiusercontent.com.", "x.sdmnt1.oaiusercontent.com", "x.web-sandbox.oaiusercontent.com"):
            with self.assertRaises(UploadError):
                approved_file_host({"download_url": "https://" + host + "/x"}, set())

    def test_observed_azure_host_only(self):
        host = "oaisdmntpraustraliaeast.blob.core.windows.net"
        self.runner.hosts.clear()
        self.files[0]["download_url"] = "https://" + host + "/container/object?sig=fixture"
        self.assertEqual(approved_file_host(self.files[0], set()), host)
        self.assertEqual(self.runner.upload(self.files, ["test"], self.scope)["status"], "uploaded")
        self.assertEqual(self.runner.health()["default_observed_azure_host_count"], 1)
        self.assertEqual(self.runner.health()["file_host_policy_version"], 2)
        self.assertEqual(self.runner.health()["diagnostics_version"], 8)
        with self.assertRaises(UploadError):
            approved_file_host(self.files[0], {"files.oaiusercontent.com"})
        self.assertEqual(approved_file_host(self.files[0], {host}), host)
        for rejected in (
            "oaisdmntprfake.blob.core.windows.net",
            "oaisdmntpraustraliaeast2.blob.core.windows.net",
            "anotheraccount.blob.core.windows.net",
            "oaisdmntpraustraliaeast.dfs.core.windows.net",
            "oaisdmntpraustraliaeast.blob.core.windows.net.evil.example",
            "oaisdmntpraustraliaeast.blob.core.windows.net.",
            "fake.oaisdmntpraustraliaeast.blob.core.windows.net",
        ):
            with patch("runner.socket.getaddrinfo") as dns:
                with self.assertRaises(UploadError) as err:
                    download({"download_url": "https://" + rejected + "/x?sig=fixture"}, set(), 100)
                self.assertEqual(err.exception.code, "FILE_HOST_NOT_APPROVED")
                dns.assert_not_called()
                self.assertNotIn("fixture", str(err.exception))

    def test_azure_download_uses_same_network_guards(self):
        host = "oaisdmntpraustraliaeast.blob.core.windows.net"
        file = {"download_url": "https://" + host + "/container/object?sig=fixture"}
        private = (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.1", 443))
        with patch("runner.socket.getaddrinfo", return_value=[private]), patch("runner.PinnedHTTPSConnection") as cls:
            with self.assertRaises(UploadError) as err:
                download(file, set(), 100)
            self.assertEqual(err.exception.code, "NON_PUBLIC_FILE_HOST")
            cls.assert_not_called()
        public = (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 443))
        with patch("runner.socket.getaddrinfo", return_value=[public]), patch("runner.PinnedHTTPSConnection") as cls:
            conn = cls.return_value
            response = conn.getresponse.return_value.__enter__.return_value
            response.status = 302
            with self.assertRaises(UploadError) as err:
                download(file, set(), 100)
            self.assertEqual(err.exception.code, "FILE_REDIRECT_BLOCKED")
            cls.assert_called_once_with(host, [public])
            response.read.assert_not_called()
            response.status = 200
            response.length = 0
            response.read.return_value = b"<html>fixture</html>"
            self.assertEqual(download(file, set(), 100), b"<html>fixture</html>")

    def test_non_public_or_mixed_dns_rejected(self):
        file = {"download_url": "https://files.oaiusercontent.com/x"}
        good = (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 443))
        for bad in ("127.0.0.1", "10.0.0.1", "169.254.169.254", "224.0.0.1", "100.64.0.1",
                    "::1", "fc00::1", "::ffff:8.8.8.8", "64:ff9b::a00:1"):
            family = socket.AF_INET6 if ":" in bad else socket.AF_INET
            addr = (bad, 443, 0, 0) if family == socket.AF_INET6 else (bad, 443)
            with patch("runner.socket.getaddrinfo", return_value=[good, (family, socket.SOCK_STREAM, 6, "", addr)]), \
                    patch("runner.PinnedHTTPSConnection") as conn:
                with self.assertRaises(UploadError) as err:
                    download(file, set(), 100)
                self.assertEqual(err.exception.code, "NON_PUBLIC_FILE_HOST")
                conn.assert_not_called()

    def test_connection_uses_checked_sockaddr_and_original_tls_name(self):
        addr = (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 443))
        with patch("runner.socket.socket") as sock, patch("runner.socket.getaddrinfo") as dns, \
                patch("runner.ssl.create_default_context") as tls:
            conn = PinnedHTTPSConnection("files.oaiusercontent.com", [addr])
            conn.connect()
            sock.return_value.connect.assert_called_once_with(addr[4])
            tls.return_value.wrap_socket.assert_called_once_with(sock.return_value, server_hostname="files.oaiusercontent.com")
            dns.assert_not_called()

    def test_download_status_limits_and_no_redirect(self):
        file = {"download_url": "https://files.oaiusercontent.com/a?sig=secret"}
        addr = (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 443))
        with patch("runner.socket.getaddrinfo", return_value=[addr]), patch("runner.PinnedHTTPSConnection") as cls:
            conn = cls.return_value
            response = conn.getresponse.return_value.__enter__.return_value
            response.length = 0
            response.status = 200
            response.read.return_value = b"abc"
            self.assertEqual(download(file, set(), 3), b"abc")
            cls.assert_called_once_with("files.oaiusercontent.com", [addr])
            conn.request.assert_called_once_with("GET", "/a?sig=secret", headers={"Accept-Encoding": "identity"})
            response.read.assert_called_once_with(4)
            for status, data, code in [(302, b"", "FILE_REDIRECT_BLOCKED"), (403, b"", "FILE_HTTP_ERROR"),
                                      (200, b"abcd", "FILE_SIZE_LIMIT"), (200, b"", "FILE_SIZE_LIMIT")]:
                response.status = status
                response.read.return_value = data
                with self.assertRaises(UploadError) as err:
                    download(file, set(), 3)
                self.assertEqual(err.exception.code, code)
                self.assertNotIn("secret", str(err.exception))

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
