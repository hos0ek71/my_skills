import asyncio
import json

import pytest

from backend.agent_engine import AgentEngine
from unittest.mock import Mock

import httpx
import test_agent as agent_fixture

from backend.agent_contract import ADD_EQUIPMENT, ToolProfile
from backend.agent_engine import validate_plan
from backend.agent_provider import CloudflareProvider
from backend.agent_tools import ClarificationNeeded, ToolExecutor
from test_agent import COMPARE, response


CHANGE = 'propose_routine_change'
SWAP = 'PULL B의 하이로우를 랫풀다운으로 바꿔 줘.'


@pytest.mark.parametrize(('message', 'name', 'args'), [
    (COMPARE, 'get_progress', {'exercise': '하이로우', 'equipment': '너틸러스'}),
    (SWAP, CHANGE, {'action': 'replace_exercise', 'routine': 'PULL B',
                    'exercise': '랫풀다운', 'replacement': '하이로우'}),
    ('PULL B에서 하이로우를 랫풀다운으로 바꾸지 말아 줘.', CHANGE,
     {'action': 'replace_exercise', 'routine': 'PULL B', 'exercise': '하이로우', 'replacement': '랫풀다운'}),
    ('PULL B에서 하이로우를 랫풀다운으로 바꿔 주고 풀업도 추가해 줘.', CHANGE,
     {'action': 'replace_exercise', 'routine': 'PULL B', 'exercise': '하이로우', 'replacement': '랫풀다운'}),
])
def test_retained_a_rejects_incomplete_comparison_and_wrong_change(message, name, args):
    provider = agent_fixture.Provider(response((name, json.dumps(args))))
    executor = Mock(spec=ToolExecutor)
    executor.version.return_value = 1
    executor.execute.return_value = {'state': 'read_result', 'result': {}}
    engine = AgentEngine(provider, executor, (message,))
    assert (asyncio.run(engine.chat(message)))['state'] == 'needs_clarification'
    executor.execute.assert_not_called()


@pytest.mark.parametrize('profile', [ToolProfile(), ToolProfile(equipment='B'),
                                    ToolProfile(comparison=True, equipment='C', restore='C')])
def test_replace_plan_verifies_direction_for_all_profiles(profile):
    for file in ('cases.json', 'holdout.json'):
        fixtures = json.loads((agent_fixture.FIXTURES / file).read_text())
        for case_id, _, message, expected in fixtures:
            if case_id not in {'swap01', 'swap02', 'swap03', 'swap04', 'hold10'}:
                continue
            [(name, correct)] = expected
            reverse = {**correct, 'exercise': correct['replacement'], 'replacement': correct['exercise']}
            validate_plan(message, [(name, correct)])
            with pytest.raises(ClarificationNeeded):
                validate_plan(message, [(name, reverse)])
            for args, state in ((correct, 'awaiting_approval'), (reverse, 'needs_clarification')):
                provider = agent_fixture.Provider(response((name, json.dumps(args))))
                provider.profile = profile
                executor = Mock(spec=ToolExecutor)
                executor.version.return_value = 1
                executor.execute.return_value = {'state': 'awaiting_approval'}
                engine = AgentEngine(provider, executor, (message,))
                assert asyncio.run(engine.chat(message))['state'] == state, case_id
                assert executor.execute.call_count == (1 if args is correct else 0)


@pytest.mark.parametrize(('message', 'args', 'expected'), agent_fixture.PROGRESS_BRAND_CASES)
def test_direct_progress_plan_preserves_the_requested_brand(message, args, expected):
    plan = [('get_progress', args)]
    if expected == 'needs_clarification':
        with pytest.raises(ClarificationNeeded):
            validate_plan(message, plan)
    else:
        validate_plan(message, plan)


def test_cloudflare_request_and_engine_use_the_same_candidate_schema():
    request_bodies = []

    def handle(request):
        request_bodies.append(json.loads(request.content))
        args = json.dumps({'routine': 'PULL B', 'exercise': '하이로우', 'equipment': '너틸러스'})
        return httpx.Response(200, json=response((ADD_EQUIPMENT, args)))

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            provider = CloudflareProvider(client, 'a' * 32, 'synthetic-token',
                                          profile=ToolProfile(equipment='C'))
            executor = Mock(spec=ToolExecutor)
            executor.version.return_value = 1
            executor.execute.return_value = {'state': 'awaiting_approval'}
            text = 'PULL B에 너틸러스 하이로우를 추가해 줘.'
            engine = AgentEngine(provider, executor, (text,))
            audit = {}
            result = await engine.chat(text, audit=audit)
            assert result['state'] == 'awaiting_approval'
            assert audit['model_calls'][0][0] == ADD_EQUIPMENT
            assert executor.execute.call_args.args[0][0][1]['action'] == 'add_equipment'

    asyncio.run(run())
    offered = {row['function']['name']: row['function']['parameters'] for row in request_bodies[0]['tools']}
    assert 'add_equipment' not in offered[CHANGE]['properties']['action']['enum']
    assert 'equipment' not in offered[CHANGE]['properties']
    assert offered[ADD_EQUIPMENT]['required'] == ['routine', 'exercise', 'equipment']
