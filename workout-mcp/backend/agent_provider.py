"""Fixed Cloudflare REST transport for the isolated Workout agent."""

import json
import re

import httpx

from .agent_contract import BASELINE, EXERCISES, OPTIMIZED_TOOLS, ROUTINES, tool_definitions


MODEL = '@cf/google/gemma-4-26b-a4b-it'
MAX_RESPONSE_BYTES = 64 * 1024


OPTIMIZED_SYSTEM = (
    'Route the Korean Workout request directly to the matching tool. Use exact enum values, '
    'explicit arguments only, and minimal output. If a required detail is missing, ask a short '
    'question in Korean without calling a tool. A request to approve or apply gets a short Korean '
    'refusal without a tool. Changes are previews only.'
)

def _unique_pairs(pairs):
    values = {}
    for key, value in pairs:
        if key in values:
            raise ValueError('duplicate JSON key')
        values[key] = value
    return values


def _reject_constant(_value):
    raise ValueError('non-finite JSON number')


def strict_json(value):
    return json.loads(value, object_pairs_hook=_unique_pairs, parse_constant=_reject_constant)


class ProviderError(Exception):
    def __init__(self, code='agent_unavailable'):
        super().__init__(code)
        self.code = code


class CloudflareTransport:
    def __init__(self, client, account_id, token):
        if not re.fullmatch(r'[a-fA-F0-9]{32}', account_id) or not re.fullmatch(r'[A-Za-z0-9_.-]+', token):
            raise ValueError('invalid Workers AI credentials')
        self._client = client
        self._url = f'https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/v1/chat/completions'
        self._token = token

    async def complete(self, body, timeout):
        if self._client is not None:
            return await self._post(self._client, body, timeout)
        async with httpx.AsyncClient(trust_env=False, follow_redirects=False) as client:
            return await self._post(client, body, timeout)

    async def _post(self, client, body, timeout):
        try:
            async with client.stream(
                'POST', self._url, headers={'Authorization': f'Bearer {self._token}'},
                json=body, timeout=timeout, follow_redirects=False,
            ) as response:
                content = bytearray()
                async for chunk in response.aiter_bytes():
                    if len(content) + len(chunk) > MAX_RESPONSE_BYTES:
                        raise ProviderError('invalid_model_output')
                    content.extend(chunk)
                if response.status_code == 429:
                    try:
                        errors = strict_json(content).get('errors', [])
                        exhausted = any(item.get('code') == 3036 for item in errors)
                    except (ValueError, AttributeError, TypeError, RecursionError):
                        exhausted = False
                    raise ProviderError('agent_quota_exhausted' if exhausted else 'agent_rate_limited')
                if response.status_code in (408, 504):
                    raise ProviderError('agent_timeout')
                if response.status_code != 200:
                    raise ProviderError()
                try:
                    output = strict_json(content)
                except (ValueError, RecursionError):
                    raise ProviderError('invalid_model_output') from None
        except httpx.TimeoutException:
            raise ProviderError('agent_timeout') from None
        except httpx.HTTPError:
            raise ProviderError() from None
        if not isinstance(output, dict) or output.get('model') not in (None, MODEL, MODEL.removeprefix('@cf/')):
            raise ProviderError('invalid_model_output')
        return output


class CloudflareProvider:
    def __init__(self, client, account_id, token, *, profile=BASELINE):
        self._transport = CloudflareTransport(client, account_id, token)
        self._profile = profile
        self._tools = tool_definitions(profile)

    @property
    def profile(self):
        return self._profile

    async def infer(self, public_message, timeout):
        body = {
            'model': MODEL, 'tool_choice': 'auto', 'temperature': 0,
            'stream': False, 'max_tokens': 512, 'chat_template_kwargs': {'enable_thinking': False},
            'messages': [{'role': 'system', 'content': OPTIMIZED_SYSTEM},
                         {'role': 'user', 'content': public_message}],
            'tools': self._tools,
        }
        return await self._transport.complete(body, timeout)
