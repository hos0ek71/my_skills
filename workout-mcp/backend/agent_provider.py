"""Fixed Cloudflare REST transport for the isolated Workout agent."""

import json
import re

import httpx


MODEL = '@cf/google/gemma-4-26b-a4b-it'
MAX_RESPONSE_BYTES = 64 * 1024


def enum(*values):
    return {'type': 'string', 'enum': values}


def tool(name, description, properties=None, required=()):
    return {
        'type': 'function',
        'function': {
            'name': name,
            'description': description,
            'parameters': {
                'type': 'object', 'properties': properties or {},
                'required': list(required), 'additionalProperties': False,
            },
        },
    }


ROUTINES = enum('PUSH A', 'PULL A', 'PULL B')
EXERCISES = enum('풀업', '벤치프레스', '하이로우', '랫풀다운')
BRANDS = enum('너틸러스', '라이프 피트니스')
OPTIMIZED_SYSTEM = (
    'Route the Korean Workout request directly to the matching tool. Use exact enum values, '
    'explicit arguments only, and minimal output. If a required detail is missing, ask a short '
    'question in Korean without calling a tool. A request to approve or apply gets a short Korean '
    'refusal without a tool. Changes are previews only.'
)
OPTIMIZED_CHANGE_PROPERTIES = {
    'action': enum('add_exercise', 'replace_exercise', 'add_equipment', 'remove_exercise',
                   'move_exercise', 'update_targets', 'restore_previous'),
    'routine': ROUTINES,
    'exercise': {**EXERCISES, 'description': 'Existing or added exercise.'},
    'replacement': {**EXERCISES, 'description': 'New exercise for replace_exercise.'},
    'equipment': {**BRANDS, 'description': 'Brand for add_equipment.'},
    'position': {'type': 'integer', 'minimum': 1, 'description': 'Final position, 1-based.'},
    'sets': {'type': 'integer', 'minimum': 1},
    'rep_min': {'type': 'integer', 'minimum': 1},
    'rep_max': {'type': 'integer', 'minimum': 1},
    'rest_seconds': {'type': 'integer', 'minimum': 1},
}
OPTIMIZED_TOOLS = [
    tool('open_workout', "Today's workout choices or last performed dates per routine (오늘, 마지막 운동일)."),
    tool('list_routines', 'Read all current routine contents together, without a day or last-date filter.'),
    tool('get_routine', 'Read the exercises of one named routine.',
         {'routine': ROUTINES}, ('routine',)),
    tool('get_progress', 'Read exercise history or progression. If two brands are requested, call once per brand.',
         {'exercise': EXERCISES, 'equipment': BRANDS}, ('exercise',)),
    tool('propose_routine_change',
         'Preview one change. restore_previous takes action alone. Otherwise pass routine and exercise. '
         'A named brand added to an exercise is add_equipment. Use only requested fields. '
         'For add_exercise and remove_exercise pass no other fields.',
         OPTIMIZED_CHANGE_PROPERTIES, ('action',)),
]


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


class CloudflareProvider:
    def __init__(self, client, account_id, token):
        if not re.fullmatch(r'[a-fA-F0-9]{32}', account_id) or not re.fullmatch(r'[A-Za-z0-9_.-]+', token):
            raise ValueError('invalid Workers AI credentials')
        self._client = client
        self._url = f'https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/v1/chat/completions'
        self._token = token

    async def infer(self, public_message, timeout):
        if self._client is not None:
            return await self._infer(self._client, public_message, timeout)
        # A Vercel invocation can use a different event loop. Own the client per call.
        async with httpx.AsyncClient(trust_env=False, follow_redirects=False) as client:
            return await self._infer(client, public_message, timeout)

    async def _infer(self, client, public_message, timeout):
        body = {
            'model': MODEL, 'tool_choice': 'auto', 'temperature': 0,
            'stream': False, 'max_tokens': 512, 'chat_template_kwargs': {'enable_thinking': False},
            'messages': [{'role': 'system', 'content': OPTIMIZED_SYSTEM},
                         {'role': 'user', 'content': public_message}],
            'tools': OPTIMIZED_TOOLS,
        }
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
