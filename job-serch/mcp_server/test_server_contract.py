import asyncio
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


class ServerContractTest(unittest.TestCase):
    def test_launcher_identifiers_only_come_from_validated_operator_settings(self):
        from server import render_launcher

        mapping = {"applied": "10000000-0000-4000-8000-000000000001",
                   "criteria": "10000000-0000-4000-8000-000000000002",
                   "projects": "10000000-0000-4000-8000-000000000003"}
        with patch.dict(os.environ, {"JOB_SEARCH_NOTION_SOURCES": json.dumps(mapping)}):
            html = render_launcher()
            for identifier in mapping.values():
                self.assertIn(f"collection://{identifier}", html)
        with patch.dict(os.environ, {"JOB_SEARCH_NOTION_SOURCES": '{"applied":"</script>"}'}):
            self.assertNotIn('collection://10000000-', render_launcher())
            self.assertIn('설정이 필요합니다', render_launcher())
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'config.json'
            path.write_text(json.dumps({'notion_sources': mapping}), encoding='utf-8')
            path.chmod(0o600)
            with patch.dict(os.environ, {"JOB_SEARCH_CONFIG_FILE": str(path), "JOB_SEARCH_NOTION_SOURCES": ""}):
                self.assertIn(mapping['applied'], render_launcher())
                path.chmod(0o644)
                self.assertNotIn(mapping['applied'], render_launcher())
    def test_stdio_exposes_v9_and_rejects_inbox_paths(self):
        async def verify(root):
            inbox = Path(root) / "inbox"
            inbox.mkdir(mode=0o700)
            params = StdioServerParameters(
                command=sys.executable, args=[str(Path(__file__).with_name("server.py"))],
                env={**os.environ, "JOB_SEARCH_DATA": str(Path(root) / "state"), "JOB_SEARCH_INBOX": str(inbox)},
            )
            async with stdio_client(params) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    tools = {t.name: t for t in (await session.list_tools()).tools}
                    self.assertEqual(len(tools), 23)
                    self.assertEqual(set(tools["begin_inbox_pipeline"].inputSchema["required"]),
                                     {"applied", "notion_scope"})
                    self.assertFalse(tools["get_next_review_batch"].annotations.readOnlyHint)
                    launcher = tools["open_job_search"]
                    self.assertTrue(launcher.annotations.readOnlyHint)
                    self.assertEqual(launcher.inputSchema["properties"], {})
                    launch_view = await session.read_resource(launcher.meta["ui"]["resourceUri"])
                    self.assertEqual(launch_view.contents[0].mimeType, "text/html;profile=mcp-app")
                    self.assertIn("ui/message", launch_view.contents[0].text)
                    opened = await session.call_tool("open_job_search", {})
                    self.assertFalse(opened.isError)
                    self.assertEqual(opened.structuredContent["state"], "ready")
                    self.assertEqual(json.loads((await session.call_tool("list_runs", {})).content[0].text), [])
                    rejected_launch = await session.call_tool("open_job_search", {"path": str(inbox)})
                    self.assertTrue(rejected_launch.isError)
                    dashboard = tools["get_review_progress"].meta["ui"]["resourceUri"]
                    view = await session.read_resource(dashboard)
                    self.assertEqual(view.contents[0].mimeType, "text/html;profile=mcp-app")
                    self.assertIn("get_review_progress", view.contents[0].text)
                    contract = await session.call_tool("get_judgment_schema", {})
                    sample = json.loads(contract.content[0].text)
                    self.assertEqual(sample["schema"], tools["submit_review_batch"].inputSchema["properties"]["judgments"]["items"])
                    health = await session.call_tool("health_check", {})
                    self.assertEqual(json.loads(health.content[0].text)["diagnostics_version"], 11)
                    self.assertEqual(tools["begin_inbox_pipeline"].inputSchema["properties"]["mode"]["default"], "full")
                    empty = await session.call_tool("inspect_input_folder", {"mode": "incremental"})
                    self.assertEqual(json.loads(empty.content[0].text)["status"], "empty")
                    self.assertEqual(json.loads(empty.content[0].text)["mode"], "incremental")
                    rejected = await session.call_tool("inspect_input_folder", {"path": str(inbox.parent)})
                    self.assertTrue(rejected.isError)

        with tempfile.TemporaryDirectory() as root:
            asyncio.run(asyncio.wait_for(verify(root), timeout=15))
