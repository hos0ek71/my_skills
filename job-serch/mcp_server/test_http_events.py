"""Contract test through the real ASGI endpoint and MCP SDK."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

TEST_SOURCES = json.dumps({name: f"10000000-0000-4000-8000-{i:012d}"
                           for i, name in enumerate(("applied", "criteria", "projects"), 1)})

PROBE = """
import base64, json, os
from starlette.testclient import TestClient
from server import create_http_app, runner, EVENTS_TOKEN

scope = "지원목록 0/0 · 취업 기준 1/1 · 프로젝트 1/1"
run = runner.store_inputs([("page.html", b"<html></html>")], [], scope)["run_id"]
runner.events.send = lambda url, body, headers: (200, body)
headers = {"Accept":"application/json, text/event-stream", "Authorization":"Bearer "+EVENTS_TOKEN}
with TestClient(create_http_app(), base_url="http://127.0.0.1:8787") as client:
    def call(method, params=None, *, auth=True):
        req = {"id": 1, "jsonrpc":"2.0", "method":method}
        if params is not None:
            req["params"] = params
        response = client.post("/mcp", json=req, headers=headers if auth else {})
        if not auth:
            assert response.status_code == 401, response.status_code
        else:
            assert response.status_code == 200, response.text
        return response.json()
    init = call("initialize", {"protocolVersion":"2025-03-26", "capabilities":{},
                               "clientInfo":{"name":"test","version":"1"}})
    assert init["result"]["capabilities"]["events"] == {}, init
    tools = call("tools/list")["result"]["tools"]
    assert len(tools) == 24, len(tools)
    lookup = {"name": "get_notion_sources", "arguments": {}}
    assert call("tools/call", lookup, auth=False)["error"]["code"] == -32024
    assert call("tools/call", lookup)["result"]["structuredContent"] == {
        "sources": json.loads(os.environ["JOB_SEARCH_NOTION_SOURCES"]),
    }
    assert "open_job_search" in {tool["name"] for tool in tools}
    assert call("events/list", auth=False)["error"]["code"] == -32024
    events = call("events/list")["result"]["events"]
    assert set(e["name"] for e in events) == {"pipeline.started","pipeline.review_ready","pipeline.completed","pipeline.failed","review.continuation_ready"}
    payload = {"name":"pipeline.review_ready","arguments":{"run_id":run},
               "delivery":{"mode":"webhook","url":"https://receiver.example.org/one",
                           "secret":"whsec_"+base64.b64encode(b"x"*32).decode()}}
    assert call("events/subscribe",payload)["result"]["id"].startswith("sub_")
    payload["delivery"].pop("secret")
    assert call("events/unsubscribe",payload)["result"] == {}
    assert not runner.events.active_review(run)
runner.close()
"""


class HTTPEventsTest(unittest.TestCase):
    def test_http_without_an_owner_never_dispatches_to_mcp(self):
        probe = """
from starlette.testclient import TestClient
from server import create_http_app, runner
with TestClient(create_http_app(), base_url="http://127.0.0.1:8787") as client:
    response = client.post("/mcp", headers={"Accept": "application/json, text/event-stream"},
                           json={"jsonrpc":"2.0","id":1,"method":"tools/list"})
    assert response.status_code == 503, response.status_code
runner.close()
"""
        with tempfile.TemporaryDirectory() as temp:
            env = {key: value for key, value in os.environ.items()
                   if not key.startswith("JOB_SEARCH_")}
            run = subprocess.run([sys.executable, "-c", probe, "--http"], cwd=Path(__file__).parent,
                                 env={**env, "JOB_SEARCH_DATA": temp},
                                 capture_output=True, text=True, timeout=15)
            self.assertEqual(run.returncode, 0, run.stderr)

    def test_authenticated_discovery_tools_subscribe_and_unsubscribe(self):
        with tempfile.TemporaryDirectory() as temp:
            run = subprocess.run([sys.executable, "-c", PROBE, "--http"], cwd=Path(__file__).parent,
                                 env={**os.environ, "JOB_SEARCH_DATA": temp,
                                      "JOB_SEARCH_DEV_MCP_TOKEN": "x" * 48,
                                      "JOB_SEARCH_NOTION_SOURCES": TEST_SOURCES},
                                 capture_output=True, text=True, timeout=15)
            self.assertEqual(run.returncode, 0, run.stderr)

    def test_oauth_metadata_and_token_authenticate_the_same_event_endpoint(self):
        oauth_setup = """
from cryptography.hazmat.primitives.asymmetric import rsa
import jwt
import time
from server import oauth
key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
public = {**json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key())), "kid":"mcp"}
oauth.load = lambda _url: {"keys":[public]}
EVENTS_TOKEN = jwt.encode({"iss":oauth.issuer,"aud":oauth.resource,"sub":oauth.subject,
                           "scope":oauth.scope,"exp":int(time.time())+60}, key,
                          algorithm="RS256", headers={"kid":"mcp"})
"""
        probe = PROBE.replace('headers = {"Accept"', oauth_setup+'\nheaders = {"Accept"')
        probe = probe.replace('    init = call("initialize"', '''
    metadata = client.get("/.well-known/oauth-protected-resource/mcp")
    assert metadata.status_code == 200
    assert metadata.json()["resource"] == oauth.resource
    assert metadata.json()["authorization_servers"] == [oauth.issuer]
    denied = client.post("/mcp", json={"jsonrpc":"2.0","id":1,"method":"events/list"})
    assert denied.status_code == 401
    assert 'resource_metadata=' in denied.headers['www-authenticate']
    init = call("initialize"''')
        with tempfile.TemporaryDirectory() as temp:
            run = subprocess.run([sys.executable, "-c", probe, "--http"], cwd=Path(__file__).parent,
                                 env={**os.environ, "JOB_SEARCH_DATA": temp, "JOB_SEARCH_DEV_MCP_TOKEN":"",
                                      "JOB_SEARCH_NOTION_SOURCES": TEST_SOURCES,
                                      "JOB_SEARCH_OAUTH_ISSUER": "https://issuer.example.org/",
                                      "JOB_SEARCH_OAUTH_JWKS_URL": "https://issuer.example.org/jwks",
                                      "JOB_SEARCH_OAUTH_RESOURCE": "https://tunnel.example.org/mcp",
                                      "JOB_SEARCH_OAUTH_SUBJECT": "owner", "JOB_SEARCH_OAUTH_SCOPE":"job-search"},
                                 capture_output=True, text=True, timeout=15)
            self.assertEqual(run.returncode, 0, run.stderr)
