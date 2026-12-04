"""Preview-only runtime configuration and sanitized evaluation telemetry."""

import json
import re
from urllib.parse import urlsplit

from psycopg import ProgrammingError
from psycopg.conninfo import conninfo_to_dict

from .agent_provider import MODEL, CloudflareProvider


PREVIEW_MODE = 'live-preview'


def uses_preview_workout(env):
    environments = {env.get('VERCEL_ENV'), env.get('VERCEL_TARGET_ENV')}
    if 'preview' in environments:
        return True
    if environments == {'production'}:
        return False
    # Keep explicit isolation intent even when deployment metadata is missing.
    return env.get('WORKOUT_AGENT_MODE') == PREVIEW_MODE or any(
        key.startswith('WORKOUT_AGENT_PREVIEW_') for key in env
    )


def preview_resource(env):
    host = env.get('VERCEL_URL', '')
    if (env.get('VERCEL') != '1' or env.get('VERCEL_ENV') != 'preview'
            or env.get('VERCEL_TARGET_ENV') != 'preview' or env.get('WORKOUT_AGENT_MODE') != PREVIEW_MODE
            or host == env.get('VERCEL_PROJECT_PRODUCTION_URL')
            or not re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.vercel\.app', host)):
        return None
    return f'https://{host}/mcp'


def valid_preview_services(dsn, issuer):
    try:
        database = conninfo_to_dict(dsn)
        auth = urlsplit(issuer)
        port = auth.port
    except (ProgrammingError, ValueError):
        return False
    return (bool(database.get('dbname', '').strip()) and all(database.get('host', '').split(','))
            and 'service' not in database and auth.scheme == 'https' and bool(auth.hostname)
            and not any(character.isspace() for character in issuer)
            and auth.username is None and auth.password is None
            and port in (None, 443) and auth.path in ('', '/') and not auth.query and not auth.fragment)


def preview_provider(env):
    if (not preview_resource(env)
            or env.get('WORKOUT_AGENT_ENABLED') != 'yes' or env.get('WORKOUT_AGENT_MODEL', MODEL) != MODEL):
        return None
    try:
        return CloudflareProvider(None, env.get('CLOUDFLARE_ACCOUNT_ID', ''), env.get('CLOUDFLARE_API_TOKEN', ''))
    except ValueError:
        return None


def preview_audit(audit):
    # AgentEngine supplies enum-validated tool calls and scalar timings only.
    fields = ('auth_ms', 'provider_ms', 'server_ms', 'usage', 'finish_reason', 'call_count',
              'validated_calls', 'execution_entered', 'state', 'error', 'proposal_token_issued')
    row = {key: audit[key] for key in fields if key in audit}
    print('workout_agent_preview ' + json.dumps(row, ensure_ascii=False), flush=True)
