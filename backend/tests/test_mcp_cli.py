"""MCP server + CLI tests (stub API client — no server, no network)."""
from __future__ import annotations

import json

import pytest

from nexus.cli import main as cli_main
from nexus.mcp_server import McpServer


class FakeClient:
    def __init__(self):
        self.created: list[dict] = []

    def health(self):
        return {"status": "ok", "version": "4.1.0", "llm_available": False, "runs": {"total": 1}}

    def providers(self):
        return {"providers": [{"name": "p1", "kind": "openai", "model": "m", "available": True,
                               "local": True, "calls": 2, "tokens_in": 10, "tokens_out": 5}]}

    def test_provider(self, name):
        return {"ok": True, "test": {"latency_ms": 12}, "models_count": 3}

    def create_run(self, payload):
        self.created.append(payload)
        return {"run_id": "run-1", "status": "queued"}

    def get_run(self, run_id):
        return {
            "run_id": run_id, "status": "complete", "mode": "demo",
            "options": {"depth": "quick"}, "error": None,
            "result": {
                "sources": [{"id": "S1"}], "findings": [{"id": "F1"}],
                "verification": {"coverage": 1.0},
                "critique": {"confidence": "MEDIUM"},
                "report": {"executive_summary": "Summary text.",
                           "key_findings": ["Finding one."]},
                "warnings": [],
            },
        }

    def list_runs(self, limit=24, status=None):
        return [{"run_id": "run-1", "status": "complete", "depth": "quick",
                 "question": "Q?", "confidence": "MEDIUM"}]

    def export(self, run_id, fmt):
        return b"# Brief\n"

    def run_research(self, *, question, depth="standard", mode="auto", tiers=None,
                     wait=True, timeout=600.0, **extra):
        self.created.append({"question": question, "depth": depth, "mode": mode,
                             "tiers": tiers, **extra})
        if not wait:
            return {"run_id": "run-1", "status": "running"}
        return self.get_run("run-1")


def _rpc(server, method, params=None, msg_id=1):
    return server.handle({"jsonrpc": "2.0", "id": msg_id, "method": method, "params": params or {}})


def test_mcp_initialize_and_tools_list():
    server = McpServer(FakeClient())
    resp = _rpc(server, "initialize", {"protocolVersion": "2024-11-05"})
    assert resp["result"]["serverInfo"]["name"] == "nexus-research"
    assert resp["result"]["protocolVersion"] == "2024-11-05"

    resp = _rpc(server, "tools/list", msg_id=2)
    names = {t["name"] for t in resp["result"]["tools"]}
    assert {"nexus_research", "nexus_run_status", "nexus_export", "nexus_providers"} <= names

    assert server.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    assert _rpc(server, "ping")["result"] == {}


def test_mcp_research_tool_waits_and_summarizes():
    client = FakeClient()
    server = McpServer(client)
    resp = _rpc(server, "tools/call", {
        "name": "nexus_research",
        "arguments": {"question": "Does X work?", "depth": "quick", "mode": "demo"},
    })
    payload = json.loads(resp["result"]["content"][0]["text"])
    assert payload["run_id"] == "run-1"
    assert payload["status"] == "complete"
    assert payload["confidence"] == "MEDIUM"
    assert client.created and client.created[0]["question"] == "Does X work?"


def test_mcp_unknown_tool_and_method():
    server = McpServer(FakeClient())
    resp = _rpc(server, "tools/call", {"name": "nope", "arguments": {}})
    assert resp["result"]["isError"] is True
    resp = _rpc(server, "bogus/method")
    assert resp["error"]["code"] == -32601


def test_cli_health_providers_and_run(capsys):
    client = FakeClient()
    assert cli_main(["health"], client=client) == 0
    assert "NEXUS 4.1.0" in capsys.readouterr().out

    assert cli_main(["providers"], client=client) == 0
    out = capsys.readouterr().out
    assert "p1" in out and "local" in out

    assert cli_main(["run", "Does", "X", "work?", "--depth", "quick", "--mode", "demo"], client=client) == 0
    out = capsys.readouterr().out
    assert "complete" in out and "Summary text." in out

    assert cli_main(["run", "Later?", "--no-wait"], client=client) == 0
    assert capsys.readouterr().out.strip() == "run-1"


def test_cli_export_stdout(capsys):
    client = FakeClient()
    assert cli_main(["export", "run-1", "--format", "md"], client=client) == 0
    assert capsys.readouterr().out == "# Brief\n"
