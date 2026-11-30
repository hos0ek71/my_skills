import socket
import unittest
from unittest.mock import MagicMock, patch

from test_collector import load

load()
from safe_http import CONNECTION_POOL, HTTPSPool, open_pinned


class PoolTest(unittest.TestCase):
    def test_reuse_only_complete_same_host_response_and_recheck_dns(self):
        one = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("1.1.1.1",443))]
        private = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1",443))]
        two = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8",443))]
        conn1 = MagicMock()
        conn1.sock.getpeername.return_value = ("1.1.1.1",443)
        first = conn1.getresponse.return_value
        first.length, first.will_close = 0, False
        first.isclosed.return_value = True
        conn2 = MagicMock()
        second = conn2.getresponse.return_value
        second.length, second.will_close = 9, False
        second.isclosed.return_value = False
        pool = HTTPSPool()
        token = CONNECTION_POOL.set(pool)
        try:
            with patch("safe_http.socket.getaddrinfo", side_effect=[one,one,private,two]),                  patch("safe_http.PinnedHTTPSConnection", side_effect=[conn1,conn2]) as transport:
                for _ in range(2):
                    with open_pinned("https://example.org/", {}, 2):
                        pass
                self.assertEqual(transport.call_count, 1)
                with self.assertRaisesRegex(ValueError, "non_public"):
                    with open_pinned("https://example.org/", {}, 2):
                        pass
                with open_pinned("https://example.org/", {}, 2):
                    pass
                self.assertEqual(transport.call_count, 2)
                conn1.close.assert_called_once()
                conn2.close.assert_called_once()
                self.assertFalse(pool.idle)
        finally:
            CONNECTION_POOL.reset(token)
            pool.close()
