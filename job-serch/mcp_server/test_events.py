"""Contract tests for the authenticated webhook extension."""
import base64
import hashlib
import hmac
import json
from pathlib import Path
import tempfile
import unittest

from events import EventError, EventStore, iso, signature, webhook_url

RUN = "a" * 32
KEY = b"x" * 32
SECRET = "whsec_" + base64.b64encode(KEY).decode()
URL = "https://receiver.example.org/mcp-events/one"
NAME = "pipeline.review_ready"


class EventStoreTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.now = 1_800_000_000
        self.status = {RUN: "uploaded"}
        self.calls = []
        self.codes = []
        self.db = self.make_store()

    def make_store(self, owner="owner"):
        return EventStore(self.root, owner=owner, access=self.status.get, send=self.send, clock=lambda: self.now)

    def send(self, url, envelope, headers):
        self.calls.append((url, json.loads(envelope), headers))
        body = self.calls[-1][1]
        if body.get("type") == "verification":
            return 200, json.dumps({"challenge": body["challenge"]}).encode()
        return (self.codes.pop(0) if self.codes else 200), b""

    def params(self, **extra):
        return {"name": NAME, "arguments": {"run_id": RUN},
                "delivery": {"mode": "webhook", "url": URL, "secret": SECRET}, **extra}

    def event(self, run=RUN):
        return {"eventId": "evt_fixture", "name": NAME, "timestamp": iso(self.now),
                "data": {"run_id": run, "status": "awaiting_judgments", "phase": "pack", "state_version": 2,
                         "listing_rows": 1, "processed": 1, "review_ready": True, "results_ready": False,
                         "recoverable": False, "error_code": None}, "cursor": None}

    def test_challenge_idempotent_refresh_and_scoped_delivery(self):
        sub = self.db.subscribe(self.params(ttlMs=1000))
        self.assertIsNone(sub["cursor"])
        self.assertEqual(self.calls[0][2]["X-MCP-Subscription-Id"], sub["id"])
        self.now += .5
        updated = self.db.subscribe(self.params(ttlMs=3000))
        self.assertEqual(sub["id"], updated["id"])
        self.assertNotEqual(sub["refreshBefore"], updated["refreshBefore"])
        self.assertEqual(len(self.calls), 1)
        self.status[RUN] = "awaiting_judgments"
        self.db.record([{**self.event("b"*32), "eventId":"evt_other"}, self.event()])
        self.assertTrue(self.db.deliver_one())
        self.assertEqual(self.calls[-1][1]["eventId"], "evt_fixture")
        self.assertFalse(self.db.deliver_one())

    def test_event_persists_with_stable_id_across_retry_and_restart(self):
        self.db.subscribe(self.params())
        self.status[RUN] = "awaiting_judgments"
        self.db.record([self.event()])
        self.codes.extend([503, 200])
        self.assertTrue(self.db.deliver_one())
        self.assertFalse(self.db.deliver_one())
        self.now += 61
        self.db = self.make_store()
        self.db.record([self.event()])
        self.assertTrue(self.db.deliver_one())
        self.assertEqual(self.calls[-1][1]["eventId"], self.calls[-2][1]["eventId"])
        self.assertNotEqual(self.calls[-1][2]["webhook-timestamp"], self.calls[-2][2]["webhook-timestamp"])
        self.assertFalse(self.db.deliver_one())

    def test_unsubscribe_expiry_revocation_and_terminal_http(self):
        params = self.params(ttlMs=1000)
        self.db.subscribe(params)
        self.now += 2
        self.db.record([self.event()])
        self.assertFalse(self.db.deliver_one())
        self.db.subscribe(self.params())
        self.status[RUN] = None
        self.db.record([{**self.event(), "eventId":"evt_revoked"}])
        self.assertFalse(self.db.deliver_one())
        self.status[RUN] = "running"
        self.db.subscribe(self.params())
        self.status[RUN] = "awaiting_judgments"
        self.db.record([{**self.event(), "eventId":"evt_gone"}])
        self.codes.append(410)
        self.assertTrue(self.db.deliver_one())
        self.db.record([{**self.event(), "eventId":"evt_after"}])
        self.assertFalse(self.db.deliver_one())
        params["delivery"].pop("secret")
        params.pop("ttlMs")
        self.assertEqual(self.db.unsubscribe(params), {})
        self.assertEqual(self.db.unsubscribe(params), {})

    def test_bad_filter_bad_callback_and_late_subscription(self):
        for argument in ({"run_id":"b"*32}, {"run_id":RUN,"all":True}):
            with self.assertRaises(EventError):
                self.db.subscribe({**self.params(), "arguments": argument})
        self.db.record([self.event()])
        self.status[RUN] = "awaiting_judgments"
        with self.assertRaises(EventError) as caught:
            self.db.subscribe(self.params())
        self.assertEqual(caught.exception.code, -32026)
        self.assertEqual(self.calls, [])

    def test_signature_covers_exact_bytes(self):
        body = b'{"answer":42}'
        expected = base64.b64encode(hmac.digest(KEY, b"evt.1700." + body, hashlib.sha256)).decode()
        self.assertEqual(signature(KEY, "evt", 1700, body), "v1," + expected)
        self.assertNotEqual(signature(KEY, "evt", 1700, body+b" "), "v1," + expected)

    def test_disallowed_callback_forms(self):
        for url in ("http://receiver.example.org/x", "https://127.0.0.1/x",
                    "https://localhost/x", "https://receiver.example.org/x#secret",
                    "https://u:p@receiver.example.org/x"):
            with self.assertRaises(ValueError):
                webhook_url(url)

    def test_invalid_challenge_and_sensitive_extra_fields_are_rejected(self):
        self.db.send = lambda *_args: (200, b'{"challenge":"wrong"}')
        with self.assertRaises(EventError) as caught:
            self.db.subscribe(self.params())
        self.assertEqual((caught.exception.code, caught.exception.data), (-32015, {"reason":"challenge_failed"}))
        bad = self.event()
        bad["data"]["notion_data"] = "private"
        with self.assertRaises(ValueError):
            self.db.record([bad])

    def test_413_abandons_and_rotation_signs_with_both_keys(self):
        first = self.db.subscribe(self.params())
        replacement = self.params()
        replacement["delivery"]["secret"] = "whsec_" + base64.b64encode(b"y"*32).decode()
        self.assertEqual(self.db.subscribe(replacement)["id"], first["id"])
        self.status[RUN] = "awaiting_judgments"
        self.db.record([self.event()])
        self.codes.append(413)
        self.assertTrue(self.db.deliver_one())
        self.assertEqual(len(self.calls[-1][2]["webhook-signature"].split()), 2)
        self.now += 3600
        self.assertFalse(self.db.deliver_one())

    def test_delivery_is_reconciled_when_journal_was_indexed_without_owner(self):
        self.db.subscribe(self.params())
        self.status[RUN] = "awaiting_judgments"
        event = self.event()
        self.make_store(owner=None).record([event])
        self.db = self.make_store()
        self.db.record([event])
        self.assertTrue(self.db.deliver_one())
        self.assertFalse(self.db.deliver_one())

    def test_post_refuses_mixed_dns_before_opening_tls(self):
        from unittest.mock import patch
        import socket
        from events import post_webhook
        addresses = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 443))
                     for ip in ("1.1.1.1", "127.0.0.1")]
        with patch("events.socket.getaddrinfo", return_value=addresses), patch("safe_http.PinnedHTTPSConnection") as connection:
            with self.assertRaises(ValueError):
                post_webhook(URL, b"{}", {})
            connection.assert_not_called()

    def test_no_replay_or_delivery_to_a_new_owner(self):
        self.db.subscribe(self.params())
        self.status[RUN] = "awaiting_judgments"
        self.db.record([self.event()])
        self.assertFalse(self.make_store(owner="different").deliver_one())
        with self.assertRaises(EventError) as caught:
            self.db.subscribe(self.params(cursor="previous"))
        self.assertEqual(caught.exception.code, -32026)
