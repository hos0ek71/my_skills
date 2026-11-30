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
    def test_notion_source_errors_are_bounded_and_do_not_disclose_config(self):
        from server import call_tool

        async def read():
            return await call_tool("get_notion_sources", {})

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            with patch.dict(os.environ, {"JOB_SEARCH_CONFIG_FILE": str(path), "JOB_SEARCH_NOTION_SOURCES": ""}):
                missing = asyncio.run(read())
                self.assertTrue(missing.isError)
                self.assertEqual(json.loads(missing.content[0].text)["error"], "NOTION_SOURCES_MISSING")
                path.write_text('{"notion_sources":{"applied":"private-marker"}}', encoding="utf-8")
                path.chmod(0o600)
                invalid = asyncio.run(read())
                self.assertTrue(invalid.isError)
                self.assertEqual(json.loads(invalid.content[0].text)["error"], "NOTION_SOURCES_INVALID")
                self.assertNotIn("private-marker", invalid.content[0].text)
                with patch.dict(os.environ, {"JOB_SEARCH_NOTION_SOURCES": "null"}):
                    invalid_override = asyncio.run(read())
                    self.assertEqual(json.loads(invalid_override.content[0].text)["error"], "NOTION_SOURCES_INVALID")
                path.chmod(0o644)
                unreadable = asyncio.run(read())
                self.assertEqual(json.loads(unreadable.content[0].text)["error"], "NOTION_SOURCES_UNREADABLE")
                self.assertNotIn(str(path), unreadable.content[0].text)

    def test_stdio_exposes_v9_and_rejects_inbox_paths(self):
        async def verify(root):
            mapping = {name: f"10000000-0000-4000-8000-{i:012d}"
                       for i, name in enumerate(("applied", "criteria", "projects"), 1)}
            config = Path(root) / "private.json"
            config.write_text(json.dumps({"notion_sources": mapping, "unrelated": "private-marker"}))
            config.chmod(0o600)
            inbox = Path(root) / "inbox"
            inbox.mkdir(mode=0o700)
            params = StdioServerParameters(
                command=sys.executable, args=[str(Path(__file__).with_name("server.py"))],
                env={**os.environ, "JOB_SEARCH_DATA": str(Path(root) / "state"), "JOB_SEARCH_INBOX": str(inbox),
                     "JOB_SEARCH_CONFIG_FILE": str(config), "JOB_SEARCH_NOTION_SOURCES": ""},
            )
            async with stdio_client(params) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    tools = {t.name: t for t in (await session.list_tools()).tools}
                    self.assertEqual(len(tools), 24)
                    getter = tools["get_notion_sources"]
                    self.assertTrue(getter.annotations.readOnlyHint)
                    self.assertFalse(getter.inputSchema["additionalProperties"])
                    self.assertEqual(set(getter.outputSchema["properties"]["sources"]["required"]), set(mapping))
                    sources = await session.call_tool("get_notion_sources", {})
                    self.assertFalse(sources.isError)
                    self.assertEqual(sources.structuredContent, {"sources": mapping})
                    self.assertNotIn("private-marker", sources.content[0].text)
                    self.assertTrue((await session.call_tool("get_notion_sources", {"path": str(config)})).isError)
                    self.assertEqual(set(tools["begin_inbox_pipeline"].inputSchema["required"]),
                                     {"applied", "notion_scope"})
                    self.assertFalse(tools["get_next_review_batch"].annotations.readOnlyHint)
                    launcher = tools["open_job_search"]
                    self.assertTrue(launcher.annotations.readOnlyHint)
                    self.assertEqual(launcher.inputSchema["properties"], {})
                    launch_view = await session.read_resource(launcher.meta["ui"]["resourceUri"])
                    self.assertEqual(launch_view.contents[0].mimeType, "text/html;profile=mcp-app")
                    self.assertIn("ui/message", launch_view.contents[0].text)
                    self.assertIn("get_notion_sources", launch_view.contents[0].text)
                    self.assertNotIn(mapping["applied"], launch_view.contents[0].text)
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
