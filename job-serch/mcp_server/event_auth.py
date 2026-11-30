"""Single-owner OAuth resource server for the loopback MCP endpoint."""
import hashlib
import http.client
import json
import re
from pathlib import Path
import sys
import threading
import time

import jwt

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "rank-companies/scripts"))
from safe_http import open_pinned, parse_https


def public_jwks(url):
    with open_pinned(url, {"Accept": "application/json"}, timeout=5) as response:
        if response.status != 200:
            raise ValueError("JWKS endpoint is unavailable")
        raw = response.read(65_537)
        if len(raw) > 65_536:
            raise ValueError("JWKS response exceeds limit")
        return json.loads(raw)


class OAuthOwner:
    def __init__(self, issuer, jwks_url, resource, subject, scope, *, load=public_jwks):
        for url in (issuer, jwks_url, resource):
            if parse_https(url).fragment:
                raise ValueError("Invalid OAuth configuration")
        if not subject or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,80}", scope):
            raise ValueError("Missing OAuth owner or scope")
        self.issuer, self.jwks_url, self.resource = issuer, jwks_url, resource
        self.subject, self.scope, self.load = subject, scope, load
        self.owner = hashlib.sha256(json.dumps([issuer, resource, subject, scope]).encode()).hexdigest()
        self.lock = threading.Lock()
        self.keys, self.refreshed = {}, None

    def metadata(self):
        return {"resource": self.resource, "authorization_servers": [self.issuer],
                "bearer_methods_supported": ["header"], "scopes_supported": [self.scope]}

    def key(self, kid):
        with self.lock:
            now = time.monotonic()
            age = now - self.refreshed if self.refreshed is not None else float("inf")
            if age >= 300 or (kid not in self.keys and age >= 30):
                self.refreshed = now
                self.keys = {}
                jwks = self.load(self.jwks_url)["keys"]
                if not isinstance(jwks, list) or len(jwks) > 64:
                    raise ValueError("Invalid JWKS")
                for item in jwks:
                    if (isinstance(item, dict) and item.get("kty") == "RSA"
                            and item.get("use", "sig") == "sig" and item.get("alg", "RS256") == "RS256"):
                        kid_value = item.get("kid")
                        if not isinstance(kid_value, str) or not 0 < len(kid_value) <= 128 or kid_value in self.keys:
                            continue
                        public = jwt.PyJWK.from_dict(item, algorithm="RS256").key
                        if public.key_size >= 2048:
                            self.keys[kid_value] = public
            return self.keys.get(kid)

    def check(self, authorization):
        label, _, token = authorization.partition(" ")
        if label.lower() != "bearer" or not token or len(token) > 16384:
            return 401
        try:
            header = jwt.get_unverified_header(token)
            kid = header.get("kid")
            if header.get("alg") != "RS256" or not isinstance(kid, str) or not 0 < len(kid) <= 128:
                return 401
            key = self.key(kid)
            if key is None:
                return 401
            claims = jwt.decode(token, key, algorithms=["RS256"], issuer=self.issuer, audience=self.resource,
                                options={"require": ["iss", "aud", "sub", "exp"]})
        except (jwt.PyJWTError, OSError, ValueError, KeyError, TypeError, http.client.HTTPException):
            return 401
        scopes = claims.get("scope")
        return 200 if claims["sub"] == self.subject and isinstance(scopes, str) and self.scope in scopes.split() else 403
