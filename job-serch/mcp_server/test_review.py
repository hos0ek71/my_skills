import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from review import ReviewQueue, error
from judgment_schema import judgment_errors


REVISION = "a" * 64


def packet(n, text="지원 요건과 실제 업무"):
    return {"row_id": n, "posting_id": str(n), "status": "ok", "body": text}


def decision(n, value="pass"):
    return {"row_id": n, "decision": value, "summary": "공개 공고의 업무와 프로젝트를 대조함",
            "warnings": [], "evidence": {"job": {"value": "백엔드 운영", "source": "공고 본문",
                                                 "status": "확인된 사실", "score": 4}}}


class ReviewTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "evaluation.sqlite"
        self.now = 1000
        self.queue = ReviewQueue(self.path, clock=lambda: self.now)
        self.packets = {i: packet(i) for i in (1, 2, 3)}
        self.queue.initialize(REVISION, "b"*64, self.packets, [])

    def test_schema_decision_score_and_conditional_reason(self):
        self.assertFalse(judgment_errors(decision(1)))
        bad = decision(1, "far")
        bad["evidence"]["job"]["score"] = 6
        self.assertIn("evidence.job.score", {e["field"] for e in judgment_errors(bad)})
        self.assertTrue(judgment_errors(decision(1, "unknown")))
        self.assertTrue(judgment_errors(decision(1, "check")))

    def test_partial_success_survives_process_restart(self):
        lease = self.queue.lease(self.packets, REVISION)
        result = self.queue.submit(REVISION, lease["batch_id"], lease["lease_id"],
                                   [decision(1), decision(2, "bad"), decision(99), decision(3), decision(3)], lambda row, delivered: [])
        self.assertEqual(result["saved_row_ids"], [1])
        self.assertEqual({err["row_id"] for err in result["errors"]}, {2, 3, 99})
        rebuilt = ReviewQueue(self.path, clock=lambda: self.now)
        same = rebuilt.submit(REVISION, lease["batch_id"], lease["lease_id"], [decision(1)], lambda row, delivered: [])
        self.assertEqual(same["already_saved_row_ids"], [1])
        next_lease = rebuilt.lease(self.packets, REVISION)
        self.assertEqual([p["row_id"] for p in next_lease["postings"]], [2, 3])
        rebuilt.submit(REVISION, next_lease["batch_id"], next_lease["lease_id"],
                       [decision(2), decision(3)], lambda row, delivered: [])
        self.assertEqual(len(rebuilt.completed(REVISION)), 3)

    def test_expired_lease_rejected_and_reassigned_once(self):
        first = self.queue.lease(self.packets, REVISION)
        self.assertIsNone(self.queue.lease(self.packets, REVISION)["batch_id"])
        self.now += 3600
        second = self.queue.lease(self.packets, REVISION)
        self.assertNotEqual(first["lease_id"], second["lease_id"])
        old = self.queue.submit(REVISION, first["batch_id"], first["lease_id"], [decision(1)], lambda row, delivered: [])
        self.assertEqual(old["errors"][0]["code"], "LEASE_EXPIRED")
        self.assertEqual(self.queue.progress()["saved"], 0)
        with self.assertRaises(ValueError):
            self.queue.lease(self.packets, "c"*64)

    def test_oversize_row_has_complete_evidence(self):
        temp = self.path.with_name("large.sqlite")
        queue = ReviewQueue(temp, clock=lambda: self.now)
        large = "가😀" * 10000
        packets = {1: packet(1, large)}
        queue.initialize(REVISION, "b"*64, packets, [])
        lease = queue.lease(packets, REVISION)
        first = lease["postings"][0]
        self.assertIsNotNone(first["next_offset"])
        check = lambda row, delivered: [error(1, "body", "EVIDENCE_NOT_READ", "Read all pages.")] if delivered < len(large) else []
        denied = queue.submit(REVISION, lease["batch_id"], lease["lease_id"], [decision(1)], check)
        self.assertEqual(denied["errors"][0]["code"], "EVIDENCE_NOT_READ")
        restored = first["body"]
        offset = first["next_offset"]
        while offset is not None:
            part = queue.page(packets, REVISION, lease["batch_id"], lease["lease_id"], 1, offset)
            restored += part["body"]
            offset = part["next_offset"]
        self.assertEqual(hashlib.sha256(restored.encode()).digest(), hashlib.sha256(large.encode()).digest())
        self.assertEqual(queue.submit(REVISION, lease["batch_id"], lease["lease_id"],
                                      [decision(1)], check)["saved_row_ids"], [1])


    def test_two_claimants_cannot_both_lease(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier

        gate = Barrier(2)
        def claimant(_):
            gate.wait(timeout=2)
            return ReviewQueue(self.path, clock=lambda: self.now).lease(self.packets, REVISION)

        with ThreadPoolExecutor(max_workers=2) as pool:
            leases = list(pool.map(claimant, (1, 2)))
        self.assertEqual(sum(bool(x["batch_id"]) for x in leases), 1)

    def test_retry_budget_is_bounded(self):
        for _ in range(3):
            lease = self.queue.lease(self.packets, REVISION)
            result = self.queue.submit(REVISION, lease["batch_id"], lease["lease_id"],
                                       [decision(i, "wrong") for i in (1, 2, 3)], lambda row, delivered: [])
        self.assertEqual(result["retry_row_ids"], [])
        self.assertEqual(self.queue.progress()["state"], "review_paused")
        self.queue.allow_retry()
        with self.assertRaisesRegex(ValueError, "BUDGET"):
            self.queue.allow_retry()
