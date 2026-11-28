"""Verify OAuth JWTs issued for the hosted workout MCP resource."""

import jwt
from mcp.server.auth.provider import AccessToken
from starlette.concurrency import run_in_threadpool


class OAuthTokenVerifier:
    def __init__(self, issuer, resource, keys):
        self.issuer = issuer
        self.resource = resource
        self.keys = keys

    async def verify_token(self, token):
        return await run_in_threadpool(self._verify, token)

    def _verify(self, token):
        try:
            key = self.keys.get_signing_key_from_jwt(token).key
            claims = jwt.decode(
                token, key, algorithms=['RS256'], issuer=self.issuer, audience=self.resource,
                options={'require': ['iss', 'aud', 'sub', 'exp']},
            )
        except (jwt.PyJWTError, TypeError, ValueError):
            return None

        subject = claims['sub']
        if not isinstance(subject, str) or not subject.strip():
            return None
        scopes = claims.get('scope', claims.get('scp', []))
        if isinstance(scopes, str):
            scopes = scopes.split()
        if not isinstance(scopes, list) or not all(isinstance(scope, str) for scope in scopes):
            return None
        client_id = claims.get('client_id') or claims.get('azp')
        if client_id is not None and not isinstance(client_id, str):
            return None
        return AccessToken(
            token=token, client_id=client_id or '', scopes=scopes, subject=subject,
            expires_at=claims['exp'], resource=self.resource, claims={'iss': self.issuer},
        )
