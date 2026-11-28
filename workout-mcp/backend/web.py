"""Browser version of the workout app: the same widget and tools, signed in with Clerk.

The web page sends a Clerk session token as `Authorization: Bearer`. The token's issuer and
user ID give the same row owner as the ChatGPT OAuth token, so both see the same records.
"""

import base64
import json
from urllib.parse import urlsplit

import jwt
from mcp.server.auth.middleware.auth_context import auth_context_var
from mcp.server.auth.middleware.bearer_auth import AuthenticatedUser
from mcp.server.auth.provider import AccessToken
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse

from .service import ROOT

MAX_BODY = 150_000
FRONTEND = ROOT / 'frontend'
PAGE_HEADERS = {
    'Cache-Control': 'no-store',
    'Content-Security-Policy': "frame-ancestors 'none'",
    'X-Content-Type-Options': 'nosniff',
    'Referrer-Policy': 'same-origin',
}


def publishable_key_for(issuer):
    """Clerk development keys are `pk_test_` + base64(frontend API host + '$')."""
    host = urlsplit(issuer).hostname or ''
    if not host.endswith('.clerk.accounts.dev'):
        return None
    return 'pk_test_' + base64.b64encode(f'{host}$'.encode()).decode().rstrip('=')


class SessionTokenVerifier:
    """Verify Clerk session tokens issued to the web app's own origin."""

    def __init__(self, issuer, origins, keys):
        self.issuer = issuer
        self.origins = set(origins)
        self.keys = keys

    def verify(self, token):
        try:
            key = self.keys.get_signing_key_from_jwt(token).key
            claims = jwt.decode(
                token, key, algorithms=['RS256'], issuer=self.issuer,
                options={'require': ['iss', 'sub', 'exp', 'iat'], 'verify_aud': False},
            )
        except (jwt.PyJWTError, TypeError, ValueError):
            return None
        subject = claims.get('sub')
        if not isinstance(subject, str) or not subject.strip():
            return None
        # azp is the browser origin that asked Clerk for the token; other sites' tokens are refused.
        if 'azp' in claims and claims['azp'] not in self.origins:
            return None
        if claims.get('sts') == 'pending':
            return None
        return AccessToken(
            token=token, client_id='workout-web', scopes=[], subject=subject,
            expires_at=claims['exp'], claims={'iss': self.issuer},
        )


def _page(issuer, publishable_key):
    widget = (FRONTEND / 'widget.html').read_text(encoding='utf-8')
    clerk = issuer.rstrip('/') + '/npm'
    head = (
        '<link rel="manifest" href="/manifest.webmanifest">'
        '<link rel="apple-touch-icon" href="/apple-touch-icon.png">'
        '<meta name="theme-color" content="#176c52">'
        '<meta name="apple-mobile-web-app-capable" content="yes">'
        '<meta name="apple-mobile-web-app-title" content="운동 기록">'
        f'<script defer crossorigin="anonymous" src="{clerk}/@clerk/ui@1/dist/ui.browser.js"></script>'
        f'<script defer crossorigin="anonymous" data-clerk-publishable-key="{publishable_key}" '
        f'src="{clerk}/@clerk/clerk-js@6/dist/clerk.browser.js"></script>'
        f'<script>{(FRONTEND / "web-auth.js").read_text(encoding="utf-8")}</script>'
    )
    if widget.count('</head>') != 1:
        raise RuntimeError('widget.html must contain one </head>')
    return widget.replace('</head>', head + '</head>')


def add_web_routes(api, service, *, issuer, origin, verifier, publishable_key):
    tools = {
        'open_workout': service.open, 'get_routine': service.routine, 'get_draft': service.draft,
        'save_draft': service.save_draft, 'prepare_save': service.prepare, 'commit_save': service.commit,
    }
    manifest = {
        'name': '운동 기록', 'short_name': '운동 기록', 'lang': 'ko', 'start_url': '/app', 'scope': '/',
        'display': 'standalone', 'background_color': '#ffffff', 'theme_color': '#176c52',
        'icons': [
            {'src': '/icon-512.png', 'sizes': '512x512', 'type': 'image/png', 'purpose': 'any maskable'},
            {'src': '/apple-touch-icon.png', 'sizes': '180x180', 'type': 'image/png'},
        ],
    }

    @api.get('/', include_in_schema=False)
    async def home():
        return RedirectResponse('/app')

    @api.get('/app', include_in_schema=False)
    async def app_page():
        if not publishable_key:
            return HTMLResponse('웹 로그인이 설정되지 않았습니다.', status_code=503, headers=PAGE_HEADERS)
        return HTMLResponse(_page(issuer, publishable_key), headers=PAGE_HEADERS)

    @api.get('/manifest.webmanifest', include_in_schema=False)
    async def web_manifest():
        return JSONResponse(manifest, media_type='application/manifest+json')

    def static_file(path):
        # No parameters: FastAPI would otherwise expose them as query parameters.
        async def serve():
            return FileResponse(path, headers={'Cache-Control': 'public, max-age=86400'})
        return serve

    for name in ('icon-512.png', 'apple-touch-icon.png'):
        api.add_api_route(f'/{name}', static_file(FRONTEND / name), include_in_schema=False)

    @api.post('/api/tool', include_in_schema=False)
    async def call_tool(request: Request):
        header = request.headers.get('authorization', '')
        user = verifier.verify(header[7:]) if header.lower().startswith('bearer ') else None
        if user is None:
            return JSONResponse({'error': '로그인이 필요합니다.'}, status_code=401, headers={'Cache-Control': 'no-store'})
        if request.headers.get('origin') not in (None, origin):
            return JSONResponse({'error': '허용되지 않은 출처입니다.'}, status_code=403)
        body = await request.body()
        if len(body) > MAX_BODY:
            return JSONResponse({'error': '요청이 너무 큽니다.'}, status_code=413)
        try:
            request_data = json.loads(body)
            tool = tools[request_data['name']]
            arguments = request_data.get('arguments') or {}
            if not isinstance(arguments, dict):
                raise TypeError
        except (ValueError, KeyError, TypeError):
            return JSONResponse({'error': '알 수 없는 요청입니다.'}, status_code=400)

        def run():
            context = auth_context_var.set(AuthenticatedUser(user))
            try:
                return tool(**arguments)
            except Exception as error:  # same shape the MCP tools return
                return {'state': 'error', 'error': str(error)}
            finally:
                auth_context_var.reset(context)

        result = await run_in_threadpool(run)
        return JSONResponse({'structuredContent': result}, headers={'Cache-Control': 'no-store'})
