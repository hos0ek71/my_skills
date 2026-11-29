from contextlib import contextmanager
from email.message import Message
import socket
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import collect_postings as collector


class CollectorTransportTest(unittest.TestCase):
    def test_refuse_private_or_non_https_before_connecting(self):
        local = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443))]
        with patch("socket.getaddrinfo", return_value=local) as dns, patch("socket.socket") as sock:
            self.assertFalse(collector.fetch("http://example.org/", 0)["ok"])
            dns.assert_not_called()
            self.assertFalse(collector.fetch("https://example.org/", 0)["ok"])
            sock.assert_not_called()

    def test_cross_host_redirect_is_not_followed(self):
        @contextmanager
        def redirect(url, headers, timeout):
            class Response:
                status = 302
                headers = Message()
            response = Response()
            response.headers["Location"] = "https://other.example.org/?token=private"
            yield response

        with patch.object(collector, "open_pinned", side_effect=redirect) as request:
            result = collector.fetch("https://example.org/", 0)
        self.assertFalse(result["ok"])
        self.assertNotIn("private", str(result))
        request.assert_called_once()
