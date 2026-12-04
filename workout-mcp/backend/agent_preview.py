"""Preview-only runtime configuration and sanitized evaluation telemetry."""

import json
import re

from .agent_provider import MODEL, CloudflareProvider


def uses_preview_workout(env):
    return (env.get('VERCEL') == '1' and env.get('VERCEL_ENV') == 'preview'
            and env.get('WORKOUT_AGENT_MODE') == 'live')


def preview_resource(env):
    host = env.get('VERCEL_URL', '')
    if (env.get('VERCEL_TARGET_ENV') != 'preview' or host == env.get('VERCEL_PROJECT_PRODUCTION_URL')
            or not re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.vercel\.app', host)):
        return None
    return f'https://{host}/mcp'


def preview_provider(env):
    if (not uses_preview_workout(env) or not preview_resource(env)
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
