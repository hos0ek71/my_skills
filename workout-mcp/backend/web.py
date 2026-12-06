"""Browser version of the workout app: the same widget and tools, signed in with Clerk.

The web page sends a Clerk session token as `Authorization: Bearer`. The token's issuer and
user ID give the same row owner as the ChatGPT OAuth token, so both see the same records.
"""

import base64
from html import escape
import json
import logging
from urllib.parse import urlsplit

import jwt
from mcp.server.auth.middleware.auth_context import auth_context_var
from mcp.server.auth.middleware.bearer_auth import AuthenticatedUser
from mcp.server.auth.provider import AccessToken
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse

from .service import Blocked, ROOT

MAX_BODY = 150_000
MAX_TOKEN = 16_384
FRONTEND = ROOT / 'frontend'
PAGE_HEADERS = {
    'Cache-Control': 'no-store',
    'Content-Security-Policy': "frame-ancestors 'none'; object-src 'none'; base-uri 'none'",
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

    def __init__(self, issuer, origins, keys, *, audience=None):
        self.issuer = issuer
        self.origins = set(origins)
        self.keys = keys
        self.audience = audience

    def verify(self, token):
        if not 0 < len(token) <= MAX_TOKEN:
            return None
        try:
            key = self.keys.get_signing_key_from_jwt(token).key
            claims = jwt.decode(
                token, key, algorithms=['RS256'], issuer=self.issuer, audience=self.audience,
                options={'require': ['iss', 'sub', 'exp', 'iat', 'nbf', 'sid', 'azp']
                         + (['aud'] if self.audience else []),
                         'strict_aud': True},
            )
        except (jwt.PyJWTError, TypeError, ValueError):
            return None
        subject = claims.get('sub')
        session, party = claims['sid'], claims['azp']
        if not isinstance(subject, str) or not subject.strip() or not isinstance(session, str) or not session.strip():
            return None
        if (not isinstance(party, str) or party not in self.origins or 'client_id' in claims
                or claims.get('sts') == 'pending' or (not self.audience and 'aud' in claims)):
            return None
        return AccessToken(
            token=token, client_id='workout-web', scopes=[], subject=subject,
            expires_at=claims['exp'], claims={'iss': self.issuer},
        )


def _page(issuer, publishable_key, *, agent_enabled=False, agent_mode='synthetic', review_enabled=False):
    widget = (FRONTEND / 'widget.html').read_text(encoding='utf-8')
    clerk = escape(issuer.rstrip('/') + '/npm', quote=True)
    publishable_key = escape(publishable_key, quote=True)
    head = (
        '<link rel="manifest" href="/manifest.webmanifest">'
        '<link rel="apple-touch-icon" href="/apple-touch-icon.png">'
        '<meta name="theme-color" content="#176c52">'
        '<meta name="apple-mobile-web-app-capable" content="yes">'
        '<meta name="apple-mobile-web-app-title" content="운동 기록">'
        f'<script defer crossorigin="anonymous" src="{clerk}/@clerk/ui@1.46.0/dist/ui.browser.js"></script>'
        f'<script defer crossorigin="anonymous" data-clerk-publishable-key="{publishable_key}" '
        f'src="{clerk}/@clerk/clerk-js@6.48.1/dist/clerk.browser.js"></script>'
        f'<script>{(FRONTEND / "web-auth.js").read_text(encoding="utf-8")}</script>'
    )
    if agent_enabled:
        mode = 'live' if agent_mode == 'live' else 'synthetic'
        head += ('<link rel="stylesheet" href="/agent-chat.css">'
                 f'<script id="workoutAgentScript" data-agent-mode="{mode}" '
                 'type="module" src="/agent-chat.js"></script>')
    if review_enabled:
        head += ('<link rel="stylesheet" href="/routine-review.css">'
                 '<script type="module" src="/routine-review.js"></script>')
    if widget.count('</head>') != 1:
        raise RuntimeError('widget.html must contain one </head>')
    return widget.replace('</head>', head + '</head>')


def add_web_routes(api, service, *, issuer, origin, verifier, publishable_key, agent_enabled=False,
                   agent_mode='synthetic', agent_host=None, review_enabled=False):
    tools = {
        'open_workout': service.open, 'get_routine': service.routine, 'get_draft': service.draft,
        'save_draft': service.save_draft, 'prepare_save': service.prepare, 'commit_save': service.commit,
    }
    if hasattr(service, 'progress'):
        tools['get_progress'] = service.progress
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
    async def app_page(request: Request):
        if not publishable_key:
            return HTMLResponse('웹 로그인이 설정되지 않았습니다.', status_code=503, headers=PAGE_HEADERS)
        allowed_host = agent_host is None or request.headers.get('host') == agent_host
        show_review = review_enabled and allowed_host and api.state.review_available
        return HTMLResponse(_page(issuer, publishable_key, agent_enabled=agent_enabled and allowed_host,
                                  agent_mode=agent_mode, review_enabled=show_review),
                            headers=PAGE_HEADERS)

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

    if agent_enabled:
        for name in ('agent-chat.js', 'agent-chat.css'):
            api.add_api_route(f'/{name}', static_file(FRONTEND / name), include_in_schema=False)

    if review_enabled:
        for name in ('routine-review.js', 'routine-review.css'):
            api.add_api_route(f'/{name}', static_file(FRONTEND / name), include_in_schema=False)

    @api.post('/api/tool', include_in_schema=False)
    async def call_tool(request: Request):
        header = request.headers.get('authorization', '')
        user = None
        if len(header) <= MAX_TOKEN + 7 and header.lower().startswith('bearer '):
            user = await run_in_threadpool(verifier.verify, header[7:])
        if user is None:
            return JSONResponse({'error': '로그인이 필요합니다.'}, status_code=401, headers={'Cache-Control': 'no-store'})
        if request.headers.get('origin') not in (None, origin):
            return JSONResponse({'error': '허용되지 않은 출처입니다.'}, status_code=403)
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > MAX_BODY:
                return JSONResponse({'error': '요청이 너무 큽니다.'}, status_code=413)
            body.extend(chunk)
        try:
            request_data = json.loads(body)
            tool = tools[request_data['name']]
            arguments = request_data.get('arguments', {})
            if not isinstance(arguments, dict):
                raise TypeError
        except (ValueError, KeyError, TypeError, RecursionError):
            return JSONResponse({'error': '알 수 없는 요청입니다.'}, status_code=400)

        def run():
            context = auth_context_var.set(AuthenticatedUser(user))
            try:
                return tool(**arguments)
            except Blocked as error:
                return {'state': 'error', 'error': str(error)}
            except Exception as error:
                logging.getLogger(__name__).warning('Workout web tool failed (%s)', type(error).__name__)
                return {'state': 'error', 'error': '요청을 처리하지 못했습니다. 입력을 확인하고 다시 시도하세요.'}
            finally:
                auth_context_var.reset(context)

        result = await run_in_threadpool(run)
        return JSONResponse({'structuredContent': result}, headers={'Cache-Control': 'no-store'})
