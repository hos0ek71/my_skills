import base64
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from runner import Runner, UploadError


class EventPipelineTest(unittest.TestCase):
    def test_reserve_subscribe_start_and_durable_terminal_event(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            inbox = root/"inbox"
            inbox.mkdir(mode=0o700)
            (inbox/"empty.html").write_text("""<div id="default_list_wrap"><section class="list_recruiting">
                <div class="list_body"><p class="no_result">검색 결과가 없습니다.</p></div></section></div>""")
            runner = Runner(root/"runs", [], inbox=inbox, settle_seconds=0, event_owner="private-test")
            try:
                runner.events.send = lambda _url, raw, _headers: (200, raw)
                scope = "지원목록 0/0 · 취업 기준 1/1 · 프로젝트 1/1"
                state = runner.begin_inbox([], scope, 0, prepare_only=True, notion_revision="a"*64)
                run = state["run_id"]
                self.assertEqual(state["status"], "uploaded")
                with self.assertRaises(UploadError) as caught:
                    runner.advance(run, wait_seconds=0, require_review_subscription=True)
                self.assertEqual(caught.exception.code, "REVIEW_SUBSCRIPTION_REQUIRED")
                for name in ("pipeline.review_ready", "pipeline.completed"):
                    runner.events.subscribe({"name":name,"arguments":{"run_id":run},"delivery":{
                        "mode":"webhook","url":"https://receiver.example.org/callback",
                        "secret":"whsec_"+base64.b64encode(b"x"*32).decode()}})
                state = runner.advance(run, wait_seconds=7, require_review_subscription=True)
                if state["status"] in {"queued", "running", "awaiting_judgments"}:
                    state = runner.advance(run, wait_seconds=5)
                self.assertEqual(state["status"], "complete")
                runner.reconcile_events()
                with runner.events.db() as db:
                    recorded = [json.loads(r["body"]) for r in db.execute("SELECT body FROM events ORDER BY created")]
                self.assertEqual([e["name"] for e in recorded], ["pipeline.started","pipeline.completed"])
                self.assertTrue(recorded[-1]["data"]["results_ready"])
                self.assertGreater(recorded[-1]["data"]["state_version"], recorded[0]["data"]["state_version"])
                self.assertTrue(runner.events.deliver_one())
                self.assertFalse(runner.events.deliver_one())
            finally:
                runner.close()

    def test_review_checks_sealed_pack_and_reconciles_after_index_failure(self):
        from runner import sha
        with tempfile.TemporaryDirectory() as folder:
            runner = Runner(Path(folder)/"runs", [], event_owner="private-test")
            try:
                scope = "지원목록 0/0 · 취업 기준 1/1 · 프로젝트 1/1"
                run = runner.store_inputs([("page.html", b"<html></html>")], [], scope,
                                          notion_revision="a"*64)["run_id"]
                rng = runner.path(run)
                work = rng/"work"
                work.mkdir()
                listing = work/"batches.md"
                listing.write_bytes(b"verified batch")
                report = {label: {"status":"verified","exit_code":0} for label in ("build","collect","pack")}
                report["pack"]["artifacts"] = {str(listing.resolve()): sha(listing.read_bytes())}
                (work/"manifest.json").write_text(json.dumps({"listing_rows":1,"collection":{"ok":1},"steps":report}))
                state = runner.state(rng)
                state.update(status="awaiting_judgments", exit_code=0)
                with patch.object(runner.events, "record", side_effect=OSError):
                    runner.publish_state(rng, state)
                self.assertEqual(runner.status(run)["state_version"], 1)
                runner.reconcile_events()
                runner.reconcile_events()
                with runner.events.db() as db:
                    events = [json.loads(row["body"]) for row in db.execute("SELECT body FROM events")]
                self.assertEqual([e["name"] for e in events], ["pipeline.review_ready"])
                self.assertEqual(events[0]["data"]["processed"], 1)

                with self.assertRaises(UploadError) as caught:
                    runner.advance(run, judgments=[], notion_revision="b"*64, wait_seconds=0)
                self.assertEqual(caught.exception.code, "NOTION_REVISION_MISMATCH")
                listing.write_bytes(b"tampered")
                self.assertIsNone(runner.transition_event(rng, runner.state(rng)))
            finally:
                runner.close()

    def test_nonempty_review_then_partial_outputs_through_harness(self):
        from runner import HARNESS
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            inbox = root/"inbox"
            inbox.mkdir(mode=0o700)
            notice = {"@type":"JobPosting", "title":"개발", "identifier":{"value":"123"},
                      "hiringOrganization":{"name":"테스트"}, "url":"https://www.jobkorea.co.kr/Recruit/GI_Read/123"}
            (inbox/"in.html").write_text('<script type="application/ld+json">'+json.dumps(notice)+'</script>')
            wrapper = root/"harness_stub_transport.py"
            wrapper.write_text(f"""
import runpy, subprocess, sys
from pathlib import Path
harness = runpy.run_path({str(HARNESS)!r})
real = subprocess.run
def isolated_collect(argv, **kwargs):
    if str(harness['COLLECT']) not in argv:
        return real(argv, **kwargs)
    collector = runpy.run_path(str(harness['COLLECT']))
    collect = collector['collect']
    collect.__globals__['fetch'] = lambda url, sleep: {{"ok": False, "code": 0, "error": "fixture",
                                                        "text": "", "final": url}}
    collect(Path(argv[3]), Path(argv[argv.index('--out') + 1]))
    return subprocess.CompletedProcess(argv, 0, "", "")
if __name__ == "__main__":
    subprocess.run = isolated_collect
    harness['main']()
else:
    globals().update({{k:v for k,v in harness.items() if not k.startswith("__")}})
""")
            runner = Runner(root/"runs", [], inbox=inbox, settle_seconds=0, harness=wrapper,
                            event_owner="private-test")
            delivered = []

            def callback(_url, raw, _headers):
                result = json.loads(raw)
                if "eventId" in result:
                    delivered.append(result)
                return 200, raw

            try:
                runner.events.send = callback
                scope = "지원목록 0/0 · 취업 기준 1/1 · 프로젝트 1/1"
                revision = "a"*64
                run = runner.begin_inbox([], scope, 0, prepare_only=True, notion_revision=revision)["run_id"]
                for name in ("pipeline.review_ready", "pipeline.completed"):
                    runner.events.subscribe({"name":name,"arguments":{"run_id":run},"delivery":{
                        "mode":"webhook","url":"https://receiver.example.org/callback",
                        "secret":"whsec_"+base64.b64encode(b"z"*32).decode()}})
                ready = runner.advance(run, wait_seconds=5, require_review_subscription=True)
                self.assertEqual(ready["status"], "awaiting_judgments")
                self.assertTrue(runner.events.deliver_one())
                self.assertEqual(delivered[0]["name"], "pipeline.review_ready")
                judged = runner.advance(run, judgments=[{"row_id":1, "decision":"insufficient", "summary":"Fixture body unavailable"}],
                                        wait_seconds=5, merge_judgments=True, notion_revision=revision)
                self.assertEqual(judged["status"], "partial")
                self.assertTrue(runner.events.deliver_one())
                self.assertEqual(delivered[1]["data"]["status"], "partial")
                self.assertEqual(len(runner.outputs(run, final=True)), 3)
                self.assertFalse(runner.events.deliver_one())
            finally:
                runner.close()

    def test_existing_v9_review_does_not_emit_a_new_start_during_finalize(self):
        with tempfile.TemporaryDirectory() as folder:
            runner = Runner(Path(folder)/"runs", [])
            try:
                run = runner.store_inputs([("page.html", b"<html></html>")], [],
                    "지원목록 0/0 · 취업 기준 1/1 · 프로젝트 1/1")["run_id"]
                directory = runner.path(run)
                state = runner.state(directory)
                state.update(status="running", phase="finalize", state_version=2)
                self.assertIsNone(runner.transition_event(directory, state))
            finally:
                runner.close()
