import json
from pathlib import Path
import sys
import time
import unittest

from cryptography.hazmat.primitives.asymmetric import rsa
import jwt

from event_auth import OAuthOwner


class OAuthTest(unittest.TestCase):
    def test_jwt_signing_audience_subject_expiry_and_scope(self):
        private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        jwk = {**json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(private.public_key())), "kid": "one"}
        owner = OAuthOwner("https://issuer.example.org/", "https://issuer.example.org/jwks",
                           "https://tunnel.example.org/mcp", "owner", "job-search",
                           load=lambda _url: {"keys":[jwk]})
        claims = {"iss":owner.issuer,"aud":owner.resource,"sub":"owner","exp":int(time.time())+60,"scope":"job-search"}

        def auth(fields=claims, *, key=private, algorithm="RS256"):
            return owner.check("Bearer "+jwt.encode(fields, key, algorithm=algorithm, headers={"kid":"one"}))

        self.assertEqual(auth(), 200)
        self.assertEqual(auth({**claims,"sub":"other"}), 403)
        self.assertEqual(auth({**claims,"scope":"other"}), 403)
        self.assertEqual(auth({**claims,"aud":"https://other.example.org"}), 401)
        self.assertEqual(auth({**claims,"exp":1}), 401)
        self.assertEqual(auth({**claims,"iss":"https://other.example.org"}), 401)
        self.assertEqual(auth(key=b"x"*32, algorithm="HS256"), 401)
        self.assertEqual(owner.metadata()["authorization_servers"], [owner.issuer])
