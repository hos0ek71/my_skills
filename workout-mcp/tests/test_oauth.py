import os
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa


class OAuthTokenTest(unittest.IsolatedAsyncioTestCase):
    async def test_hosted_endpoint_is_closed_without_oauth_configuration(self):
        from app import from_environment

        with patch.dict(os.environ, clear=True):
            app = from_environment()
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app)) as client:
            response = await client.post('https://workout.test/mcp', json={})
        self.assertEqual(response.status_code, 503)

    async def test_accepts_only_signed_current_tokens_for_the_workout_resource(self):
        from backend.oauth import OAuthTokenVerifier

        issuer = 'https://identity.workout.test'
        resource = 'https://workout.test/mcp'
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        keys = Mock()
        keys.get_signing_key_from_jwt.return_value = SimpleNamespace(key=key.public_key())
        verifier = OAuthTokenVerifier(issuer, resource, keys)
        claims = {
            'iss': issuer, 'aud': resource, 'exp': int(time.time()) + 60,
            'sub': 'account-a', 'azp': 'test-client', 'scope': 'profile',
        }

        accepted = await verifier.verify_token(jwt.encode(claims, key, algorithm='RS256'))
        self.assertEqual(accepted.subject, 'account-a')
        self.assertEqual(accepted.resource, resource)
        self.assertEqual(accepted.scopes, ['profile'])

        for changed in (
            {'iss': 'https://other.test'}, {'aud': 'https://other.test/mcp'},
            {'exp': int(time.time()) - 60}, {'sub': ''}, {'sub': None},
        ):
            with self.subTest(changed=changed):
                token = jwt.encode({**claims, **changed}, key, algorithm='RS256')
                self.assertIsNone(await verifier.verify_token(token))

        untrusted = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.assertIsNone(await verifier.verify_token(jwt.encode(claims, untrusted, algorithm='RS256')))
