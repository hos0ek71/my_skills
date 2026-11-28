import asyncio
import tempfile
import unittest
from pathlib import Path

from mcp.shared.memory import create_connected_server_and_client_session

from backend.demo import create
from backend.mcp_server import WIDGET_MIME_TYPE, WIDGET_URI, create_server
from backend.service import LocalRepo, Service


class McpWorkoutTest(unittest.TestCase):
    def test_widget_contract_and_draft_recovery(self):
        with tempfile.TemporaryDirectory() as directory:
            asyncio.run(self.exercise_widget(Path(directory)))

    async def exercise_widget(self, directory):
        workbook = directory / 'demo.xlsm'
        database = directory / 'drafts.sqlite3'
        create(workbook)
        repo = LocalRepo(workbook)
        server = create_server(Service(repo, database))
        draft_id = 'v1:PUSH A:2026-11-27'
        draft = {
            'routine': 'PUSH A',
            'date': '2026-11-27',
            'memo': '복원 테스트',
            'records': [{
                'name': '바벨 인클라인 벤치프레스',
                'done': True,
                'sets': [{'id': 'set-1', 'weight': '52.5', 'reps': '11', 'active': True}],
            }],
        }

        async with create_connected_server_and_client_session(server) as client:
            tools = {tool.name: tool for tool in (await client.list_tools()).tools}
            self.assertEqual(tools['open_workout'].meta['ui']['resourceUri'], WIDGET_URI)
            self.assertEqual(set(tools) - {'open_workout'}, {
                'get_routine', 'get_draft', 'save_draft', 'prepare_save', 'commit_save',
            })
            for name, tool in tools.items():
                self.assertIsNotNone(tool.outputSchema, name)
                if name != 'open_workout':
                    self.assertEqual(tool.meta['ui'], {'visibility': ['app']})

            resource = (await client.read_resource(WIDGET_URI)).contents[0]
            self.assertEqual(resource.mimeType, WIDGET_MIME_TYPE)
            self.assertIn('운동 기록', resource.text)

            opened = await self.call(client, 'open_workout', {'routine': 'PUSH A'})
            self.assertEqual(opened['requested'], 'PUSH A')
            self.assertEqual(len(opened['routines']), 6)
            plan = await self.call(client, 'get_routine', {'routine': opened['requested']})
            self.assertEqual(sum(exercise['count'] for exercise in plan['exercises']), 14)
            self.assertTrue(plan['source_verified'])

            saved = await self.call(client, 'save_draft', {
                'id': draft_id, 'revision': 0, 'data': draft,
            })
            self.assertEqual(saved['revision'], 1)

        reopened_server = create_server(Service(repo, database))
        async with create_connected_server_and_client_session(reopened_server) as client:
            retried = await self.call(client, 'save_draft', {
                'id': draft_id, 'revision': 0, 'data': draft,
            })
            self.assertEqual(retried['revision'], 1)
            conflict = await self.call(client, 'save_draft', {
                'id': draft_id, 'revision': 0, 'data': {**draft, 'memo': '오래된 화면'},
            })
            self.assertEqual(conflict['state'], 'error')
            restored = await self.call(client, 'get_draft', {'id': draft_id})
            self.assertEqual(restored['revision'], 1)
            self.assertEqual(restored['data'], draft)

    async def call(self, client, name, arguments):
        result = await client.call_tool(name, arguments)
        self.assertFalse(result.isError, result.content)
        self.assertIsNotNone(result.structuredContent, name)
        return result.structuredContent
