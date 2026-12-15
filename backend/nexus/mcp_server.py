"""NEXUS MCP server — lets other agents (Claude Code, Cursor, …) run research.

Speaks the Model Context Protocol over stdio (JSON-RPC 2.0, newline-delimited).
No extra dependencies beyond httpx (already a core requirement): this server
is a thin, honest adapter over the public REST API.

Run it (from backend/):
  python -m nexus.mcp_server

Client config (Claude Code / Cursor style):
  {
    "mcpServers": {
      "nexus": {
        "command": "python",
        "args": ["-m", "nexus.mcp_server"],
        "cwd": "/absolute/path/to/nexus-research/backend",
        "env": {
          "NEXUS_API_BASE": "http://127.0.0.1:8000",
          "NEXUS_API_KEY": ""            // set only if NEXUS_AUTH_MODE!=off
        }
      }
    }
  }

Tools:
  nexus_research      start a run (optionally wait) → summary
  nexus_run_status    status of one run (no full payload)
  nexus_run_result    full envelope incl. sources/findings/report
  nexus_list_runs     recent runs
  nexus_export        brief as md/json/csv/bibtex/html/txt text
  nexus_providers     provider health snapshot
  nexus_health        server health
"""
from __future__ import annotations

import json
import sys
from typing import Any

from .cli import NexusApiClient, NexusApiError, summarize

PROTOCOL_VERSION = "2024-11-05"
SERVER_INFO = {"name": "nexus-research", "version": "4.1.0"}

TOOLS: list[dict[str, Any]] = [
    {
        "name": "nexus_research",
        "description": (
            "Run a multi-agent research task (SCOUT→ANALYST→VERIFIER→CRITIC→SCRIBE, "
            "with a ReAct swarm). Every claim is quote-verified against its source. "
            "Returns run_id plus a summary; wait=true blocks until completion."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "question": {"type": "string", "description": "The research question."},
                "depth": {"type": "string", "enum": ["quick", "standard", "deep", "exhaustive"], "default": "standard"},
                "mode": {"type": "string", "enum": ["auto", "live", "demo"], "default": "auto"},
                "tiers": {
                    "type": "array", "items": {"type": "string", "enum": ["surface", "academic", "code", "community", "onion"]},
                    "description": "Evidence tiers to search.",
                },
                "report_style": {"type": "string", "enum": ["analytical", "investigative", "rti", "briefing"]},
                "incognito": {"type": "boolean", "description": "Ephemeral run: hidden from history, auto-purged."},
                "wait": {"type": "boolean", "default": True},
                "timeout_sec": {"type": "number", "default": 600},
            },
            "required": ["question"],
        },
    },
    {
        "name": "nexus_run_status",
        "description": "Status/summary of one run without the full payload.",
        "inputSchema": {
            "type": "object",
            "properties": {"run_id": {"type": "string"}},
            "required": ["run_id"],
        },
    },
    {
        "name": "nexus_run_result",
        "description": "Full run envelope: sources, findings with verdicts, verification, report, metrics.",
        "inputSchema": {
            "type": "object",
            "properties": {"run_id": {"type": "string"}},
            "required": ["run_id"],
        },
    },
    {
        "name": "nexus_list_runs",
        "description": "Recent runs (newest first).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "limit": {"type": "integer", "default": 24},
                "status": {"type": "string", "enum": ["queued", "running", "complete", "error", "cancelled"]},
            },
        },
    },
    {
        "name": "nexus_export",
        "description": "Export a completed run's brief as text (format: md|json|csv|bibtex|html|txt).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "run_id": {"type": "string"},
                "format": {"type": "string", "enum": ["md", "json", "csv", "bibtex", "html", "txt"], "default": "md"},
            },
            "required": ["run_id"],
        },
    },
    {
        "name": "nexus_providers",
        "description": "Configured LLM providers with health, calls and token usage (keys never included).",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "nexus_health",
        "description": "NEXUS server health and provider availability.",
        "inputSchema": {"type": "object", "properties": {}},
    },
]


def _text_payload(data: Any, is_error: bool = False) -> dict:
    text = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False, indent=2)
    return {
        "content": [{"type": "text", "text": text}],
        "isError": is_error,
    }


class McpServer:
    def __init__(self, client: NexusApiClient):
        self.client = client

    # -- dispatch ---------------------------------------------------------- #
    def handle(self, message: dict) -> dict | None:
        method = message.get("method", "")
        msg_id = message.get("id")
        params = message.get("params") or {}

        if method.startswith("notifications/"):
            return None
        if msg_id is None:
            return None

        try:
            if method == "initialize":
                result = {
                    "protocolVersion": params.get("protocolVersion") or PROTOCOL_VERSION,
                    "capabilities": {"tools": {}},
                    "serverInfo": SERVER_INFO,
                }
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": TOOLS}
            elif method == "resources/list":
                result = {"resources": []}
            elif method == "prompts/list":
                result = {"prompts": []}
            elif method == "tools/call":
                result = self._call_tool(params.get("name", ""), params.get("arguments") or {})
            else:
                return {
                    "jsonrpc": "2.0", "id": msg_id,
                    "error": {"code": -32601, "message": f"Method not found: {method}"},
                }
        except NexusApiError as exc:
            return {
                "jsonrpc": "2.0", "id": msg_id,
                "result": _text_payload(f"NEXUS error: {exc}", is_error=True),
            }
        return {"jsonrpc": "2.0", "id": msg_id, "result": result}

    def _call_tool(self, name: str, args: dict) -> dict:
        client = self.client
        if name == "nexus_research":
            extra: dict[str, Any] = {}
            if args.get("report_style"):
                extra["report_style"] = args["report_style"]
            if args.get("incognito"):
                extra["incognito"] = True
            run = client.run_research(
                question=str(args.get("question") or ""),
                depth=str(args.get("depth") or "standard"),
                mode=str(args.get("mode") or "auto"),
                tiers=args.get("tiers") or None,
                wait=bool(args.get("wait", True)),
                timeout=float(args.get("timeout_sec") or 600),
                **extra,
            )
            return _text_payload(run if not run.get("result") else summarize(run))
        if name == "nexus_run_status":
            return _text_payload(summarize(client.get_run(str(args["run_id"]))))
        if name == "nexus_run_result":
            return _text_payload(client.get_run(str(args["run_id"])))
        if name == "nexus_list_runs":
            rows = client.list_runs(limit=int(args.get("limit") or 24), status=args.get("status"))
            return _text_payload(rows)
        if name == "nexus_export":
            raw = client.export(str(args["run_id"]), str(args.get("format") or "md"))
            return _text_payload(raw.decode("utf-8", errors="replace"))
        if name == "nexus_providers":
            return _text_payload(client.providers())
        if name == "nexus_health":
            return _text_payload(client.health())
        return _text_payload(f"Unknown tool: {name}", is_error=True)

    # -- stdio loop -------------------------------------------------------- #
    def serve(self, stdin=None, stdout=None) -> None:
        stdin = stdin or sys.stdin.buffer
        stdout = stdout or sys.stdout.buffer
        for line in stdin:
            line = line.strip()
            if not line:
                continue
            try:
                message = json.loads(line)
            except ValueError:
                continue
            response = self.handle(message)
            if response is not None:
                stdout.write((json.dumps(response, ensure_ascii=False) + "\n").encode())
                stdout.flush()


def main() -> None:
    server = McpServer(NexusApiClient())
    server.serve()


if __name__ == "__main__":
    main()
