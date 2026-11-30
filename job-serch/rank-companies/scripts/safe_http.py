"""Bounded, DNS-pinned HTTPS transport. Caller owns host and redirect policy."""
from contextlib import contextmanager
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
    def __init__(self, host, addresses, timeout=30):
        self.tls_context = ssl.create_default_context()
        super().__init__(host, port=443, timeout=timeout, context=self.tls_context)
        self.addresses = addresses

    def connect(self):
        for family, socktype, proto, _, sockaddr in self.addresses:
            raw = socket.socket(family, socktype, proto)
            try:
                raw.settimeout(self.timeout)
                raw.connect(sockaddr)
                # Keep the original DNS name for certificate validation and SNI.
                self.sock = self.tls_context.wrap_socket(raw, server_hostname=self.host)
                return
            except OSError:
                raw.close()
        raise OSError("Could not connect to a validated public address")

@contextmanager
def open_pinned(url, headers, timeout):
    parsed = parse_https(url)
    host = parsed.hostname
    addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    if not addresses or any(not public_address(address[4][0]) for address in addresses):
        raise ValueError("non_public_destination")
    connection = PinnedHTTPSConnection(host, addresses, timeout)
    target = (parsed.path or "/") + ("?" + parsed.query if parsed.query else "")
    try:
        connection.request("GET", target, headers={**headers, "Accept-Encoding": "identity"})
        with connection.getresponse() as response:
            yield response
    finally:
        connection.close()
