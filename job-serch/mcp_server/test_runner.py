import hashlib
import tempfile
import unittest
from pathlib import Path
from runner import Runner, download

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

    def test_path_traversal_rejected(self):
        with self.assertRaises(ValueError):
            self.runner.path("../secret")

if __name__=="__main__":
    unittest.main()
