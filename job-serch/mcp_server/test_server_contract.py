import asyncio
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


class ServerContractTest(unittest.TestCase):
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
