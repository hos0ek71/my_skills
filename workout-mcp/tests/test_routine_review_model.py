"""Synthetic model comparison never accepts an account snapshot or execution tool."""
import asyncio
import json

import httpx
import pytest

from backend.routine_review_synthesis import evaluate_fixture
from backend.agent_provider import CloudflareTransport, MODEL


@pytest.mark.parametrize('scenario', ['success', 'no_choice', 'invalid_id', 'foreign_evidence',
                                      'unexpected_field', 'duplicate_key', 'invalid_message', 'quota', 'timeout'])
def test_synthetic_case_has_a_single_bounded_projection(scenario):
    requests = []

    def upstream(request):
        body = json.loads(request.content)
        requests.append(body)
        assert body['model'] == MODEL and 'tools' not in body
        facts = json.loads(body['messages'][1]['content'])
        assert set(facts) == {'goal', 'priority', 'axes', 'choices'}
        assert len(facts['axes']) == 6 and facts['choices']
        assert '벤치프레스' not in request.content.decode() and 'PUSH' not in request.content.decode()
        if scenario == 'quota':
            return httpx.Response(429, json={'errors': []})
        if scenario == 'timeout':
            raise httpx.ReadTimeout('synthetic')
        choice = facts['choices'][0]
        chosen = [{'id': choice['id'], 'basis': choice['basis']}] if scenario != 'no_choice' else []
        if scenario == 'invalid_id':
            chosen[0]['id'] = 'unknown'
        if scenario == 'foreign_evidence':
            chosen[0]['basis'] = ['wrong']
        content = json.dumps({'changes':chosen, 'focus':['frequency','balance']})
        if scenario == 'unexpected_field':
            content = json.dumps({'changes':chosen,'apply':True})
        if scenario == 'duplicate_key':
            content = '{"changes":[],"changes":[]}'
        if scenario == 'invalid_message':
            return httpx.Response(200, json={'model': MODEL, 'choices': [
                {'finish_reason': 'stop', 'message': []}]})
        return httpx.Response(200, json={'model': MODEL, 'choices':[
            {'finish_reason':'stop','message':{'role':'assistant','content':content}}]})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(upstream)) as client:
            model = CloudflareTransport(client, '0'*32, 'synthetic-token')
            with pytest.raises(ValueError):
                await evaluate_fixture('private-account', model)
            assert not requests
            return await evaluate_fixture('priority', model)

    report = asyncio.run(run())
    assert len(requests) == 1 and not any(k in report for k in ('token','analysis_id'))
    if scenario in ('success','no_choice'):
        assert report['source'] == 'model'
        assert [a['axis'] for a in report['synthesis']] == ['frequency','balance']
        assert len(report['candidates']) == (1 if scenario == 'success' else 0)
    else:
        assert report['source'] == 'local'
