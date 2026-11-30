"""Bounded, DNS-pinned HTTPS transport. Caller owns host and redirect policy."""
from contextlib import contextmanager
from contextvars import ContextVar
import threading
import time
from collection_profile import count, span

CONNECTION_POOL = ContextVar('collector_https_pool', default=None)
import http.client
import ipaddress
import re
import socket
import ssl
from urllib.parse import urlsplit


def parse_https(url):
    if any(ord(c) <= 32 or ord(c) == 127 for c in url) or "\\" in url:
        raise ValueError("invalid_https_url")
    parsed = urlsplit(url)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
            or parsed.password is not None or parsed.port not in (None, 443)
            or not re.fullmatch(r"[a-z0-9.-]{1,253}", parsed.hostname)):
        raise ValueError("invalid_https_url")
    return parsed


def public_address(value):
    ip = ipaddress.ip_address(value)
    if not ip.is_global or ip.is_multicast or ip.is_reserved:
        return False
    if ip.version == 6:
        # Exclude scoped, mapped, transition and well-known NAT64 addresses.
        return (ip.scope_id is None and ip.ipv4_mapped is None
                and ip.sixtofour is None and ip.teredo is None
                and ip in ipaddress.ip_network("2000::/3"))
    return True

class PinnedHTTPSConnection(http.client.HTTPSConnection):
    """Connect to the checked sockaddr without resolving the hostname again."""
    def __init__(self, host, addresses, timeout=30, context=None):
        self.tls_context = context if context is not None else ssl.create_default_context()
        super().__init__(host, port=443, timeout=timeout, context=self.tls_context)
        self.addresses = addresses

    def connect(self):
        for family, socktype, proto, _, sockaddr in self.addresses:
            raw = socket.socket(family, socktype, proto)
            try:
                raw.settimeout(self.timeout)
                with span("tcp"):
                    raw.connect(sockaddr)
                # Keep the original DNS name for certificate validation and SNI.
                with span("tls"):
                    self.sock = self.tls_context.wrap_socket(raw, server_hostname=self.host)
                return
            except OSError:
                raw.close()
        raise OSError("Could not connect to a validated public address")

class HTTPSPool:
    """Same-origin connections, rechecked against public DNS before each use."""

    def __init__(self):
        self.context = ssl.create_default_context()
        self.idle = {}
        self.lock = threading.Lock()

    def take(self, host, addresses):
        with self.lock:
            cached = self.idle.pop(host, None)
        if not cached:
            return None
        conn, born, saved = cached
        now = time.monotonic()
        try:
            peer = conn.sock.getpeername()[0]
            if now - saved <= 15 and now - born <= 90 and any(a[4][0] == peer for a in addresses):
                return conn, born
        except (OSError, AttributeError):
            pass
        conn.close()
        return None

    def keep(self, host, conn, born):
        with self.lock:
            old = self.idle.pop(host, None)
            if old:
                old[0].close()
            if len(self.idle) >= 4:
                key = next(iter(self.idle))
                self.idle.pop(key)[0].close()
            self.idle[host] = conn, born, time.monotonic()

    def close(self):
        with self.lock:
            for conn, _, _ in self.idle.values():
                conn.close()
            self.idle.clear()


@contextmanager
def open_pinned(url, headers, timeout):
    parsed = parse_https(url)
    host = parsed.hostname
    with span("dns"):
        addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    if not addresses or any(not public_address(address[4][0]) for address in addresses):
        raise ValueError("non_public_destination")
    pool = CONNECTION_POOL.get()
    cached = pool.take(host, addresses) if pool else None
    if cached:
        connection, born = cached
        count("connections_reused")
    elif pool:
        connection, born = PinnedHTTPSConnection(host, addresses, timeout, context=pool.context), time.monotonic()
        count("connections_new")
    else:
        connection, born = PinnedHTTPSConnection(host, addresses, timeout), time.monotonic()
        count("connections_new")
    target = (parsed.path or "/") + ("?" + parsed.query if parsed.query else "")
    reusable = False
    try:
        connection.request("GET", target, headers={**headers, "Accept-Encoding": "identity"})
        with span("response_wait"):
            response = connection.getresponse()
        with response:
            yield response
            reusable = (pool is not None and response.isclosed() and response.length in (0, None)
                        and not response.will_close and connection.sock is not None)
    finally:
        if reusable:
            pool.keep(host, connection, born)
        else:
            connection.close()
