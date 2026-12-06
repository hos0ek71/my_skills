"""Evaluate the recommendation synthesizer on a named synthetic case.

The personal review HTTP path never imports this module. The entry point cannot accept
a user-supplied goal, account snapshot, exercise name, prompt or report.
"""
import asyncio
import json
from datetime import date, timedelta
from time import monotonic

from langchain_core.prompts import ChatPromptTemplate
from langsmith import tracing_context

from .agent_provider import MODEL, ProviderError, strict_json
from .routine_review_analysis import AXES, analyze
from .routines import default_internal, to_public


CASES = ('priority', 'steady', 'unknown')
SIGNALS = {'up', 'hold', 'down', 'stall', 'weight_up', 'adapting',
           'collecting', 'incomplete', 'stale', 'none'}
PROMPT = (
    '종합 운동 점검의 여섯 축을 함께 살펴보고 유지하거나 조정할 근거에 따라 우선순위를 결정해라. '
    'coverage는 각 축의 자료 상태, signals는 종목별 추세, direction은 관측된 집계의 변화다. '
    'changes에는 적절한 변경만 우선순위대로 선택한다. 선택한 id마다 주어진 basis 전체를 그대로 복사한다. '
    '변경을 권할 근거가 부족하면 빈 목록을 사용한다. focus는 함께 설명할 축 이름을 최대 3개 고른다. '
    '다른 필드, 자유 문장, 수치, 실행 요청 없이 JSON 객체 하나만 반환한다. '
    '형식은 {{"changes":[{{"id":"c1","basis":["balance-2"]}}],"focus":["balance"]}}.'
)


def _fixture(case):
    if case not in CASES:
        raise ValueError('unknown synthetic review case')
    end = date(2026, 11, 30)
    records = []
    if case != 'unknown':
        for week in range(6):
            records.append({
                'routine': 'PUSH B',
                'exercise': '벤치프레스',
                'date': (end - timedelta(weeks=week)).isoformat(),
                'record': {'reps': [12, 12, 12], 'weights': [40, 40, 40], 'unit': 'kg'},
            })
    snapshot = {
        'routine': 'PUSH B', 'today': '2026-12-02', 'base_version': 2,
        'routines': to_public(default_internal()), 'records': records,
    }
    profile = {
        'goal': 'maintenance' if case == 'steady' else 'hypertrophy',
        'priority': 'chest' if case == 'priority' else 'balanced',
        'weekly_plan': [] if case == 'unknown' else ['PUSH B', 'PULL B'],
    }
    return snapshot, profile


def _direction(previous, recent):
    if not previous or not recent:
        return 'unknown'
    if previous == recent:
        return 'stable'
    return 'higher' if recent > previous else 'lower'


def _project(report, profile):
    axes = {}
    for result in report['axes']:
        name = result['axis']
        values = result['metrics']
        item = {'coverage': result['status']}
        if name == 'progression':
            item['signals'] = sorted({s['status'] for s in values['series'] if s['status'] in SIGNALS})
        if name == 'frequency':
            item['direction'] = _direction(values['previous']['recorded_days'], values['recent']['recorded_days'])
        if name == 'volume':
            item['direction'] = _direction(sum(values['previous']['direct_sets'].values()),
                                           sum(values['recent']['direct_sets'].values()))
        axes[name] = item
    choices = [{'id': c['id'], 'kind': c['kind'], 'basis': c['evidence_ids']} for c in report['candidates']]
    return {'goal': profile['goal'], 'priority': profile['priority'], 'axes': axes, 'choices': choices}


def _resolve(output, report):
    choice, = output['choices']
    message = choice['message']
    if not isinstance(message, dict) or choice['finish_reason'] != 'stop' or message.get('tool_calls'):
        raise ValueError('unexpected completion')
    parsed = strict_json(message['content'])
    if not isinstance(parsed, dict) or set(parsed) != {'changes', 'focus'}:
        raise ValueError('unexpected fields')
    offered = {c['id']: c for c in report['candidates']}
    focus = parsed['focus']
    if (not isinstance(focus, list) or not 1 <= len(focus) <= 3
            or any(f not in AXES for f in focus) or len(set(focus)) != len(focus)):
        raise ValueError('invalid analysis axes')
    changes = parsed['changes']
    if not isinstance(changes, list) or len(changes) > len(offered):
        raise ValueError('invalid selection')
    candidates, seen = [], set()
    for row in changes:
        if not isinstance(row, dict) or set(row) != {'id', 'basis'} or row['id'] in seen:
            raise ValueError('invalid duplicate or extra change')
        candidate = offered[row['id']]
        if row['basis'] != candidate['evidence_ids']:
            raise ValueError('unverified change')
        seen.add(row['id'])
        candidates.append(candidate)
    axes = {a['axis']: a for a in report['axes']}
    synthesis = [
        {'axis': name, 'summary': axes[name]['summary'], 'evidence_ids': axes[name]['evidence_ids']}
        for name in focus
    ]
    return {**report, 'source': 'model', 'candidates': candidates, 'synthesis': synthesis}


async def evaluate_fixture(case, transport):
    started = monotonic()
    snapshot, profile = _fixture(case)
    report = analyze(snapshot, profile)
    projection = json.dumps(_project(report, profile), ensure_ascii=False, separators=(',', ':'))
    with tracing_context(enabled=False):
        prompt = ChatPromptTemplate.from_messages([('system', PROMPT), ('human', '{evidence}')])
        system, user = prompt.format_messages(evidence=projection)
    body = {
        'model': MODEL, 'temperature': 0, 'max_tokens': 512, 'stream': False,
        'chat_template_kwargs': {'enable_thinking': False}, 'response_format': {'type': 'json_object'},
        'messages': [{'role': 'system', 'content': system.content}, {'role': 'user', 'content': user.content}],
    }
    timeout = min(5, started + 8 - monotonic())
    if timeout <= 0:
        return report
    try:
        output = await asyncio.wait_for(transport.complete(body, timeout), timeout)
        return _resolve(output, report)
    except (ProviderError, asyncio.TimeoutError, ValueError, TypeError, KeyError, RecursionError):
        return report
