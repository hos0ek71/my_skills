"""Validate the full model response before permitting any Workout tool execution."""

import asyncio
import re
from time import monotonic

from .agent_contract import (
    BASELINE, BRANDS, EXERCISES, SCHEMAS, ToolProfile, check_arguments, normalize, schemas,
)
from .agent_provider import ProviderError, strict_json
from .agent_public import goal_targets
from .agent_tools import CHANGE, TARGET_KEYS, ClarificationNeeded, remaining
from .postgres_store import StaleAgentRoutine
from .workbook import Blocked


REQUEST_SECONDS = 8
PROVIDER_SECONDS = 5
MAX_MESSAGE = 1000
# Affirmative evidence for each proposed action within the declared A1 corpus.
CHANGE_EVIDENCE = {
    'add_exercise': r'추가|넣|포함',
    'replace_exercise': r'바꾸|바꿔|대신|대체|자리',
    'add_equipment': r'추가|넣|선택지|고를|후보',
    'remove_exercise': r'빼\s*줘|제거|제외',
    'move_exercise': r'옮기|옮겨|순서|배치',
    'update_targets': r'목표|휴식',
    'restore_previous': r'복원|되돌|돌아',
}
# Validate only the model-selected read against the scope expressed in the public request.
READ_EVIDENCE = {
    'open_workout': r'오늘[^.!?]*운동\s*루틴|루틴[^.!?]*마지막\s*(?:운동|으로\s*수행)',
    'list_routines': r'(?:전체|모든)\s*(?:운동\s*)?루틴|루틴\s*(?:전부|전체)',
    'get_routine': r'종목[^.!?]*?(?:있는지|구성|목록)|구성(?:을|이)?\s*(?:알려|보여|어떻게)',
    'get_progress': r'기록|진행\s*상황|정체|추세|늘(?:었|고)',
}
POSITIONS = ('첫', '두', '세', '네', '다섯', '여섯', '일곱', '여덟', '아홉', '열')


def _calls(output, audit, offered=SCHEMAS, *, paired_wire_calls=True):
    [choice] = output['choices']
    message = choice['message']
    calls = message.get('tool_calls')
    audit['call_count'] = len(calls) if type(calls) is list else 0
    finish = choice.get('finish_reason')
    audit['finish_reason'] = finish if finish in ('tool_calls', 'length', 'stop', 'content_filter') else 'other'
    if finish not in ('tool_calls', 'stop') or bool(calls) != (finish == 'tool_calls'):
        raise ValueError
    if calls is None:
        calls = []
    if type(calls) is not list or len(calls) > 2:
        raise ValueError
    result = []
    missing = False
    for call in calls:
        name, raw = call['function']['name'], call['function']['arguments']
        if call['type'] != 'function' or name not in offered or type(raw) is not str or len(raw) > 4096:
            raise ValueError
        args = strict_json(raw)
        try:
            check_arguments(name, args, offered[name])
        except ClarificationNeeded:
            missing = True
        result.append((name, args))
    if len(result) == 2 and (not paired_wire_calls or any(name != 'get_progress' for name, _ in result)
                             or result[0][1] == result[1][1]):
        raise ValueError
    if missing:
        raise ClarificationNeeded
    return result


def _ground_change(message, action):
    evidence = CHANGE_EVIDENCE.get(action)
    if evidence is None or not re.search(evidence, message):
        raise ClarificationNeeded
    if action == 'add_exercise' and (
        re.search(CHANGE_EVIDENCE['replace_exercise'], message) or any(brand in message for brand in BRANDS['enum'])
    ):
        raise ClarificationNeeded
    if action == 'restore_previous' and (
        not re.search(r'직전|바로\s*(?:이전|전)', message)
        or re.search(r'[0-9]|전전|그보다|더\s*이전', message)
    ):
        raise ClarificationNeeded


NEGATIVE = re.compile(r'지\s*(?:말|않)|하지\s*마|안\s*(?:바꿔|넣어|빼|옮겨|돌아|되돌|복원|추가)')
MULTIPLE_OPERATIONS = re.compile(
    r'(?:주고|바꾸고|추가하고|제거하고|옮기고|복원하고|되돌리고)[^.?!]*'
    r'(?:추가|넣어|제거|빼\s*줘|바꿔|조정|휴식|옮겨|복원|되돌|기록|보여)|'
    r'(?:그리고|그다음|동시에|한\s*번에\s*둘\s*다)'
)


def _replacement_roles_match(message, args):
    routine = re.escape(args['routine'])
    current = re.escape(args['exercise'])
    replacement = re.escape(args['replacement'])
    if current == replacement:
        return False
    patterns = (
        rf'{routine}(?:의|에서) {current}(?:을|를) {replacement}(?:으)?로 바꿔 줘[.!?]?',
        rf'{current} 대신 {replacement}(?:으)?로 하자[.!?] {routine} 얘기야[.!?]?',
        rf'{routine}에서 {current}(?:을|를) 빼고 그 자리에 {replacement}(?:을|를) 넣어 줘[.!?]?',
        rf'{replacement}(?:으)?로 대체하고 싶어, {routine}의 {current}(?:을|를)[.!?]?',
        rf'{routine}의 {current} 자리에는 {replacement}(?:이|가) 들어갔으면 좋겠어[.!?]?',
    )
    return any(re.fullmatch(pattern, message) for pattern in patterns)


def _ground(message, calls):
    """Verify the requested operation and the role of each supplied argument."""
    if NEGATIVE.search(message) or MULTIPLE_OPERATIONS.search(message):
        raise ClarificationNeeded
    brands = {brand for brand in BRANDS['enum'] if brand in message}
    compare = len(brands) == 2 and re.search(READ_EVIDENCE['get_progress'], message)
    if compare or len(calls) == 2:
        exercises = {exercise for exercise in EXERCISES['enum'] if exercise in message}
        if (len(calls) != 2 or len(brands) != 2 or len(exercises) != 1
                or any(name != 'get_progress' or args['exercise'] not in exercises for name, args in calls)
                or {args.get('equipment') for _, args in calls} != brands):
            raise ClarificationNeeded
    if re.search(r'브랜드(?:를|별로)?\s*비교|두\s*(?:브랜드|기구)|비교해', message) and len(brands) != 2:
        raise ClarificationNeeded
    for name, args in calls:
        if name == CHANGE:
            _ground_change(message, args['action'])
            if args['action'] == 'replace_exercise' and not _replacement_roles_match(message, args):
                raise ClarificationNeeded
            if args['action'] == 'update_targets':
                supplied = {key: args[key] for key in TARGET_KEYS.keys() & args.keys()}
                if supplied != goal_targets(message):
                    raise ClarificationNeeded
        elif not re.search(READ_EVIDENCE[name], message):
            raise ClarificationNeeded
        elif name == 'get_progress' and len(brands) == 1 and args.get('equipment') not in brands:
            raise ClarificationNeeded
        for key, value in args.items():
            if key == 'action' or key in TARGET_KEYS:
                continue
            if isinstance(value, str):
                if value not in message:
                    raise ClarificationNeeded
                continue
            explicit = rf'(?<!\d){value}\s*번째'
            if re.search(explicit, message):
                continue
            if key == 'position' and value <= len(POSITIONS) and re.search(
                    rf'{POSITIONS[value - 1]}\s*번째', message):
                continue
            raise ClarificationNeeded


def validate_plan(public, calls):
    """Share the same safety boundary with a future server-generated plan."""
    if not 1 <= len(calls) <= 2:
        raise ClarificationNeeded
    for name, args in calls:
        if name not in SCHEMAS:
            raise ValueError
        check_arguments(name, args, SCHEMAS[name])
    _ground(public, calls)


def _clarification():
    return {'state': 'needs_clarification', 'source': 'server',
            'message': '루틴, 종목, 기구 또는 목표값을 확인해 주세요. 변경 적용은 미리보기에서 직접 확인해 주세요.'}


def _error(code):
    return {'state': 'error', 'source': 'server', 'error': code}


class AgentEngine:
    def __init__(self, provider, executor, public_messages, *, public_lookup=None):
        self._provider, self._executor = provider, executor
        profile = getattr(provider, 'profile', None)
        self._profile = profile if isinstance(profile, ToolProfile) else BASELINE
        self._schemas = schemas(self._profile)
        # Synthetic runs retain exact matching. Preview uses a server-owned public phrase resolver.
        corpus = {text: text for text in public_messages if 0 < len(text) <= MAX_MESSAGE}
        self._public_lookup = public_lookup or corpus.get

    async def chat(self, message, *, deadline=None, audit=None):
        deadline = deadline if deadline is not None else monotonic() + REQUEST_SECONDS
        audit = audit if audit is not None else {}
        public = self._public_lookup(message) if type(message) is str and len(message) <= MAX_MESSAGE else None
        if public is None:
            return _clarification()
        try:
            version = await asyncio.wait_for(asyncio.to_thread(self._executor.version), remaining(deadline))
            timeout = min(remaining(deadline), PROVIDER_SECONDS)
            started = monotonic()
            try:
                output = await asyncio.wait_for(self._provider.infer(public, timeout), timeout)
            finally:
                audit['provider_ms'] = round((monotonic() - started) * 1000)
            usage = output.get('usage')
            if isinstance(usage, dict):
                audit['usage'] = {key: usage[key] for key in ('prompt_tokens', 'completion_tokens', 'total_tokens')
                                  if type(usage.get(key)) is int and usage[key] >= 0}
            try:
                model_calls = _calls(output, audit, self._schemas, paired_wire_calls=not self._profile.comparison)
                audit['model_calls'] = model_calls
                calls = normalize(model_calls)
                audit['validated_calls'] = calls
                if not calls:
                    return _clarification()
                validate_plan(public, calls)
            except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
                return _error('invalid_model_output')
            budget = remaining(deadline)
            audit['execution_entered'] = True
            result = await asyncio.wait_for(asyncio.to_thread(self._executor.execute, calls, version, deadline), budget)
            remaining(deadline)
            return {'source': 'model', **result}
        except ClarificationNeeded:
            return _clarification()
        except StaleAgentRoutine:
            return _error('stale_routine')
        except (TimeoutError, asyncio.TimeoutError):
            return _error('agent_timeout')
        except ProviderError as error:
            return _error(error.code)
        except Blocked:
            return _error('workout_unavailable')
