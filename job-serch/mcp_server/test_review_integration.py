import base64
import hashlib
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from runner import HARNESS, Runner, save
from test_review import REVISION, decision
from review_flow import CONTINUATION

SCOPE = "지원목록 0/0 · 취업 기준 1/1 · 프로젝트 1/1"


class ReviewPipelineTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.harness = self.root/"offline.py"
        self.harness.write_text(f"""
import runpy, subprocess, sys
from pathlib import Path
harness = runpy.run_path({str(HARNESS)!r})
real = subprocess.run
def collect_offline(argv, **kwargs):
    if str(harness['COLLECT']) not in argv:
        return real(argv, **kwargs)
    collector = runpy.run_path(str(harness['COLLECT']))['collect']
    collector.__globals__['fetch'] = lambda url, sleep: {{"ok":True, "code":200, "error":"",
        "text":'<div id="detail-content">테스트 본문에서 백엔드 API 운영 원문을 확인</div>',"final":url}}
    collector(Path(argv[3]), Path(argv[argv.index('--out')+1]))
    return subprocess.CompletedProcess(argv, 0, "", "")
if __name__ == "__main__":
    subprocess.run = collect_offline
    harness['main']()
else:
    globals().update({{k:v for k,v in harness.items() if not k.startswith("__")}})
""")
        self.runner = Runner(self.root/"data", [], harness=self.harness, event_owner="test-tenant")
        self.addCleanup(lambda: self.runner.close())

    def create_run(self, revision=REVISION):
        html = "".join('<script type="application/ld+json">'+json.dumps({
            "@type":"JobPosting", "title":"백엔드 개발", "identifier":{"value":str(i)},
            "hiringOrganization":{"name":f"테스트{i}"}, "url":f"https://www.jobkorea.co.kr/Recruit/GI_Read/{i}"
        })+'</script>' for i in (101, 102, 103)).encode()
        source = self.runner.store_inputs([("fixture.html", html)], [], SCOPE,
                                          **({"notion_revision":revision} if revision else {}))["run_id"]
        self.assertEqual(self.runner.advance(source, wait_seconds=5)["status"], "awaiting_judgments")
        return source

    def wait_for_outputs(self, run):
        deadline = time.monotonic()+8
        while time.monotonic()<deadline:
            state = self.runner.status(run)
            if state["status"] in {"complete", "partial", "failed"}:
                return state
            time.sleep(.05)
        self.fail("Outputs timed out")

    def test_last_saved_batch_restart_finalizes_and_preserves_download_bytes(self):
        run = self.create_run()
        batch = self.runner.next_review_batch(run, REVISION)
        result = self.runner.submit_review_batch(run, REVISION, batch["batch_id"], batch["lease_id"],
                                                  [decision(1), decision(2, "invalid"), decision(3)])
        self.assertEqual(result["saved_row_ids"], [1, 3])
        self.assertEqual(self.runner.status(run)["status"], "awaiting_judgments")
        batch = self.runner.next_review_batch(run, REVISION)
        self.assertEqual([p["row_id"] for p in batch["postings"]], [2])
        with patch.object(self.runner, "finish_review", side_effect=RuntimeError("injected interrupt")):
            with self.assertRaises(RuntimeError):
                self.runner.submit_review_batch(run, REVISION, batch["batch_id"], batch["lease_id"], [decision(2)])
        self.runner.close()
        self.runner = Runner(self.root/"data", [], harness=self.harness, event_owner="test-tenant")
        self.assertEqual(self.wait_for_outputs(run)["status"], "complete")
        files = [m for m in self.runner.outputs(run, final=True) if m["name"].endswith(".csv")]
        self.assertEqual(len(files), 2)
        for meta in files:
            self.assertGreaterEqual(meta["rows"], 3)
            raw, offset = bytearray(), 0
            while offset is not None:
                page = self.runner.read(run, meta["name"], offset, final=True)
                raw.extend(base64.b64decode(page["base64"]))
                offset = page["next_offset"]
            self.assertEqual(hashlib.sha256(raw).hexdigest(), meta["sha256"])
        self.assertFalse(self.runner.status(run)["workflow"]["delivery_verified"])

    def test_evaluation_only_link_verifies_and_preserves_source(self):
        run = self.create_run(revision=None)
        directory = self.runner.path(run)
        work = directory/"work"
        state_bytes = (directory/"state.json").read_bytes()
        path = work/"manifest.json"
        manifest = json.loads(path.read_bytes())
        manifest["scripts"][next(iter(manifest["scripts"]))] = "d"*64
        save(path, manifest)
        original = path.read_bytes()
        with patch.object(self.runner, "execute", side_effect=AssertionError("must not collect")):
            new = self.runner.resume_review(run, REVISION, migrate=True)
        linked = new["run_id"]
        self.assertNotEqual(run, linked)
        self.assertEqual(new["parent_run"], run)
        self.assertEqual(self.runner.resume_review(run, REVISION, migrate=True)["run_id"], linked)
        self.assertEqual((directory/"state.json").read_bytes(), state_bytes)
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(self.runner.next_review_batch(linked, REVISION)["postings"][0]["posting_id"], "101")


    def test_active_lease_and_subscription_bound_continuations(self):
        run = self.create_run()
        delivered = []
        def callback(_url, raw, _headers):
            message = json.loads(raw)
            if "eventId" in message:
                delivered.append(message)
            return 200, raw

        self.runner.events.send = callback
        params = {"name":CONTINUATION, "arguments":{"run_id":run},
                  "delivery":{"mode":"webhook", "url":"https://receiver.example.org/review",
                              "secret":"whsec_"+base64.b64encode(b"t"*32).decode()}}
        self.runner.events.subscribe(params)
        self.assertFalse(self.runner.review_progress(run)["activated"])
        with patch("review_flow.QUIET_SECONDS", 0):
            self.runner.reconcile_reviews()
            self.assertTrue(self.runner.review_progress(run)["activated"])
            self.assertTrue(self.runner.events.deliver_one())
            batch = self.runner.next_review_batch(run, REVISION)
            self.runner.reconcile_reviews()
            self.assertFalse(self.runner.events.deliver_one())
            queue = self.runner.review_queue(self.runner.path(run))
            with queue.db(write=True) as db:
                db.execute("UPDATE leases SET expires=0")
            self.runner.reconcile_reviews()
            self.runner.reconcile_reviews()
            self.runner.reconcile_reviews()
            self.runner.reconcile_events()
            while self.runner.events.deliver_one():
                pass
        self.assertEqual(len(delivered), 3)
        self.assertEqual(len({item["eventId"] for item in delivered}), 3)
        self.assertTrue(all(item["name"] == CONTINUATION for item in delivered))
        self.assertEqual(self.runner.submit_review_batch(run, REVISION, batch["batch_id"], batch["lease_id"],
                                                       [decision(1)])["errors"][0]["code"], "LEASE_EXPIRED")
        self.assertEqual(self.runner.next_review_batch(run, REVISION)["postings"][0]["row_id"], 1)

    def test_recovers_verified_publication_without_writing_a_second_pair(self):
        run = self.create_run()
        batch = self.runner.next_review_batch(run, REVISION)
        self.runner.submit_review_batch(run, REVISION, batch["batch_id"], batch["lease_id"],
                                       [decision(i) for i in (1, 2, 3)])
        self.assertEqual(self.wait_for_outputs(run)["status"], "complete")
        path = self.runner.path(run)
        work = path/"work"
        state = self.runner.state(path)
        manifest_path = work/"manifest.json"
        manifest = json.loads(manifest_path.read_bytes())
        names = manifest["output_publication"]["names"]
        hashes = {n:hashlib.sha256((work/n).read_bytes()).hexdigest() for n in names}
        (work/names[1]).rename(Path(manifest["output_publication"]["staging"])/names[1])
        manifest["status"] = "running"
        manifest.pop("result")
        save(manifest_path, manifest)
        state["status"] = "running"
        save(path/"state.json", state)
        self.runner.close()
        self.runner = Runner(self.root/"data", [], harness=self.harness, event_owner="test-tenant")
        self.assertEqual(self.wait_for_outputs(run)["status"], "complete")
        self.assertEqual({x.name for x in work.glob("*.csv")}, {*names, "채용공고.csv"})
        self.assertEqual({n:hashlib.sha256((work/n).read_bytes()).hexdigest() for n in names}, hashes)

    def test_imports_compatible_draft_and_rejects_changed_criteria(self):
        run = self.create_run()
        self.runner.merge_judgments(run, [decision(1)], 3)
        original = (self.runner.path(run)/"judgment-draft.json").read_bytes()
        self.assertEqual(self.runner.resume_review(run, REVISION)["saved"], 1)
        batch = self.runner.next_review_batch(run, REVISION)
        self.assertEqual([p["row_id"] for p in batch["postings"]], [2, 3])
        self.assertRaisesRegex(ValueError, "original approved",
                               self.runner.next_review_batch, run, "b"*64)
        self.assertEqual((self.runner.path(run)/"judgment-draft.json").read_bytes(), original)

    def test_status_retries_a_state_snapshot_replaced_during_read(self):
        from runner import StageError, read_regular
        run = self.create_run()
        calls = 0

        def first_read_loses_its_link(path, *args, **kwargs):
            nonlocal calls
            if path.name == "state.json":
                calls += 1
                if calls == 1:
                    raise StageError("Input file must be owned by the operator and have no hard links.")
            return read_regular(path, *args, **kwargs)

        with patch("runner.read_regular", side_effect=first_read_loses_its_link):
            self.assertEqual(self.runner.status(run)["status"], "awaiting_judgments")
        self.assertGreaterEqual(calls, 2)

    def test_cached_evidence_seal_blocks_tampered_postings(self):
        run = self.create_run()
        batch = self.runner.next_review_batch(run, REVISION)
        path = self.runner.path(run)/"work"/"postings.jsonl"
        path.write_bytes(path.read_bytes().replace("테스트 본문".encode(), "변조된 본문".encode(), 1))
        with self.assertRaisesRegex(ValueError, "seals failed"):
            self.runner.submit_review_batch(run, REVISION, batch["batch_id"], batch["lease_id"], [decision(1)])
        self.assertEqual(self.runner.review_progress(run)["saved"], 0)

    def test_image_without_attested_evidence_is_preserved_as_partial(self):
        self.harness.write_text(self.harness.read_text().replace(
            '"text":\'<div id="detail-content">테스트 본문에서 백엔드 API 운영 원문을 확인</div>\'',
            '"text":\'<div id="detail-content"><img src="https://example.org/job.png"></div>\''
        ))
        run = self.create_run()
        batch = self.runner.next_review_batch(run, REVISION)
        self.assertTrue(all(post["status"] == "image" for post in batch["postings"]))
        first = {**decision(1), "image_reviewed":False}
        invalid = self.runner.submit_review_batch(run, REVISION, batch["batch_id"], batch["lease_id"], [first])
        self.assertEqual(invalid["errors"][0]["code"], "UNAVAILABLE_EVIDENCE")
        retry = self.runner.next_review_batch(run, REVISION)
        valid = [{"row_id":i, "decision":"insufficient", "image_reviewed":False,
                  "summary":"이미지를 확인할 수 없어 요건을 판정하기 어려움"} for i in (1,2,3)]
        result = self.runner.submit_review_batch(run, REVISION, retry["batch_id"], retry["lease_id"], valid)
        self.assertEqual(result["review"]["counts"]["unavailable_reviewed"], 3)
        self.assertEqual(self.wait_for_outputs(run)["status"], "partial")
