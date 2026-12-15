"""NEXUS CLI — drive a running NEXUS server from scripts and other agents.

Examples (from backend/):
  python -m nexus.cli health
  python -m nexus.cli providers --test primary
  python -m nexus.cli run "Does X cause Y?" --depth deep --wait
  python -m nexus.cli run "Q?" --no-wait            # prints the run id
  python -m nexus.cli list --status running
  python -m nexus.cli status <run_id>
  python -m nexus.cli export <run_id> --format md --out brief.md
  python -m nexus.cli serve --port 8000

Connection: --base / $NEXUS_API_BASE (default http://127.0.0.1:8000),
auth key via --key / $NEXUS_API_KEY (Bearer; in users-mode also accepts
a session token).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

import httpx


class NexusApiError(RuntimeError):
    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


class NexusApiClient:
    """Synchronous REST client shared by the CLI and the MCP server."""

    def __init__(self, base_url: str | None = None, api_key: str | None = None,
                 timeout: float = 130.0):
        self.base_url = (base_url or os.environ.get("NEXUS_API_BASE") or "http://127.0.0.1:8000").rstrip("/")
        key = api_key if api_key is not None else os.environ.get("NEXUS_API_KEY", "")
        headers = {"Accept": "application/json"}
        if key:
            headers["Authorization"] = f"Bearer {key}"
        self._client = httpx.Client(base_url=self.base_url, headers=headers, timeout=timeout)

    def close(self) -> None:
        self._client.close()

    def _request(self, method: str, path: str, **kw):
        try:
            response = self._client.request(method, path, **kw)
        except httpx.ConnectError as exc:
            raise NexusApiError(
                f"Cannot reach NEXUS at {self.base_url} — is the server running? ({exc})",
            ) from exc
        if response.status_code >= 400:
            detail = response.text.strip()[:400]
            try:
                detail = str(response.json().get("detail") or detail)
            except ValueError:
                pass
            raise NexusApiError(f"HTTP {response.status_code}: {detail}", response.status_code)
        return response

    # -- endpoints -------------------------------------------------------- #
    def health(self) -> dict:
        return self._request("GET", "/api/health").json()

    def providers(self) -> dict:
        return self._request("GET", "/api/providers").json()

    def test_provider(self, name: str) -> dict:
        return self._request("POST", f"/api/providers/{name}/test").json()

    def create_run(self, payload: dict) -> dict:
        return self._request("POST", "/api/runs", json=payload).json()

    def create_batch(self, payload: dict) -> list:
        return self._request("POST", "/api/runs/batch", json=payload).json()

    def get_run(self, run_id: str) -> dict:
        return self._request("GET", f"/api/runs/{run_id}").json()

    def list_runs(self, limit: int = 24, status: str | None = None) -> list:
        params = {"limit": limit}
        if status:
            params["status"] = status
        data = self._request("GET", "/api/runs", params=params).json()
        return data if isinstance(data, list) else data.get("runs", [])

    def cancel_run(self, run_id: str) -> dict:
        return self._request("POST", f"/api/runs/{run_id}/cancel").json()

    def export(self, run_id: str, fmt: str) -> bytes:
        return self._request("GET", f"/api/runs/{run_id}/export", params={"format": fmt}).content

    def wait_for_run(self, run_id: str, timeout: float = 600.0, interval: float = 1.0) -> dict:
        deadline = time.monotonic() + timeout
        last: dict = {}
        while time.monotonic() < deadline:
            last = self.get_run(run_id)
            if last.get("status") in {"complete", "error", "cancelled"}:
                return last
            time.sleep(interval)
        raise NexusApiError(f"Timed out after {timeout:.0f}s waiting for run {run_id} "
                            f"(last status: {last.get('status')}).")

    def run_research(self, *, question: str, depth: str = "standard", mode: str = "auto",
                     tiers: list[str] | None = None, wait: bool = True,
                     timeout: float = 600.0, **extra) -> dict:
        payload: dict = {"question": question, "depth": depth, "mode": mode}
        if tiers:
            payload["tiers"] = tiers
        payload.update(extra)
        created = self.create_run(payload)
        run_id = created["run_id"]
        if not wait:
            return {"run_id": run_id, "status": created.get("status", "queued")}
        return self.wait_for_run(run_id, timeout=timeout)


def summarize(run: dict) -> dict:
    result = run.get("result") or {}
    report = result.get("report") or {}
    verification = result.get("verification") or {}
    findings = result.get("findings") or []
    return {
        "run_id": run.get("run_id"),
        "status": run.get("status"),
        "mode": run.get("mode"),
        "depth": (run.get("options") or {}).get("depth"),
        "confidence": (result.get("critique") or {}).get("confidence"),
        "coverage": verification.get("coverage"),
        "sources": len(result.get("sources") or []),
        "findings": len(findings),
        "executive_summary": (report.get("executive_summary") or "")[:1200],
        "key_findings": (report.get("key_findings") or [])[:8],
        "warnings": result.get("warnings") or [],
        "error": run.get("error"),
    }


# --------------------------------------------------------------------------- #
# commands
# --------------------------------------------------------------------------- #
def cmd_health(client: NexusApiClient, _args) -> int:
    data = client.health()
    print(f"NEXUS {data.get('version')} · status={data.get('status')} · "
          f"llm_available={data.get('llm_available')} · runs={data.get('runs', {}).get('total', 0)}")
    return 0


def cmd_providers(client: NexusApiClient, args) -> int:
    providers = client.providers().get("providers", [])
    if not providers:
        print("No providers configured (demo mode).")
        return 1
    for p in providers:
        mark = "OK " if p.get("available") else "DOWN"
        kind = "local" if p.get("local") else "cloud"
        print(f"[{mark}] {p['name']} ({p.get('kind')}/{kind}) {p.get('model')} "
              f"calls={p.get('calls', 0)} tokens={(p.get('tokens_in') or 0) + (p.get('tokens_out') or 0)}")
        if args.test == p["name"] or args.test == "all":
            result = client.test_provider(p["name"])
            if result.get("ok"):
                print(f"       test OK · {result.get('test', {}).get('latency_ms')}ms · "
                      f"models={result.get('models_count')}")
            else:
                print(f"       test FAIL · {result.get('error')}")
    return 0


def cmd_run(client: NexusApiClient, args) -> int:
    tiers = [t.strip() for t in args.tiers.split(",") if t.strip()] or None
    extra: dict = {}
    if args.report_style:
        extra["report_style"] = args.report_style
    if args.incognito:
        extra["incognito"] = True
    run = client.run_research(
        question=" ".join(args.question), depth=args.depth, mode=args.mode,
        tiers=tiers, wait=not args.no_wait, timeout=args.timeout, **extra,
    )
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(run, fh, indent=2, ensure_ascii=False)
        print(f"wrote {run.get('run_id')} → {args.out}")
        return 0
    if args.no_wait:
        print(run["run_id"])
        return 0
    summary = summarize(run)
    print(f"run {summary['run_id']} · {summary['status']} · {summary['mode']} · "
          f"{summary['confidence'] or '—'} confidence · {summary['sources']} sources")
    if summary["executive_summary"]:
        print("\n" + summary["executive_summary"])
    for finding in summary["key_findings"]:
        print(f"  • {finding}")
    for warning in summary["warnings"]:
        print(f"  ! {warning}", file=sys.stderr)
    if summary["error"]:
        print(f"error: {summary['error']}", file=sys.stderr)
        return 1
    return 0 if summary["status"] == "complete" else 1


def cmd_list(client: NexusApiClient, args) -> int:
    rows = client.list_runs(limit=args.limit, status=args.status)
    for row in rows:
        print(f"{row['run_id'][:8]}  {row['status']:<10} {row.get('depth', ''):<11} "
              f"{row.get('confidence') or '—':<7} {row.get('question', '')[:70]}")
    return 0


def cmd_status(client: NexusApiClient, args) -> int:
    run = client.get_run(args.run_id)
    if args.full:
        print(json.dumps(run, indent=2, ensure_ascii=False))
    else:
        print(json.dumps(summarize(run), indent=2, ensure_ascii=False))
    return 0 if run.get("status") != "error" else 1


def cmd_export(client: NexusApiClient, args) -> int:
    data = client.export(args.run_id, args.format)
    if args.out:
        with open(args.out, "wb") as fh:
            fh.write(data)
        print(f"wrote {len(data)} bytes → {args.out}", file=sys.stderr)
    else:
        sys.stdout.buffer.write(data)
    return 0


def cmd_serve(_client, args) -> int:
    import uvicorn
    uvicorn.run("main:app", host=args.host, port=args.port)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="nexus", description="NEXUS Research CLI")
    parser.add_argument("--base", default=None, help="Server base URL (default $NEXUS_API_BASE or http://127.0.0.1:8000)")
    parser.add_argument("--key", default=None, help="API key (default $NEXUS_API_KEY)")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("health", help="Server health")
    p = sub.add_parser("providers", help="List providers")
    p.add_argument("--test", default=None, metavar="NAME|all", help="Also run a live test for NAME (or all)")

    p = sub.add_parser("run", help="Start (and optionally wait for) a research run")
    p.add_argument("question", nargs="+")
    p.add_argument("--depth", default="standard", choices=["quick", "standard", "deep", "exhaustive"])
    p.add_argument("--mode", default="auto", choices=["auto", "live", "demo"])
    p.add_argument("--tiers", default="", help="Comma list: surface,academic,code,community,onion")
    p.add_argument("--report-style", default=None, choices=["analytical", "investigative", "rti", "briefing"])
    p.add_argument("--incognito", action="store_true", help="Ephemeral run: hidden from history, auto-purged")
    p.add_argument("--no-wait", action="store_true")
    p.add_argument("--timeout", type=float, default=600.0)
    p.add_argument("--out", default=None, help="Write full run JSON here")

    p = sub.add_parser("list", help="List recent runs")
    p.add_argument("--limit", type=int, default=24)
    p.add_argument("--status", default=None)

    p = sub.add_parser("status", help="Show one run")
    p.add_argument("run_id")
    p.add_argument("--full", action="store_true", help="Print the entire envelope")

    p = sub.add_parser("export", help="Download a run export")
    p.add_argument("run_id")
    p.add_argument("--format", default="md", choices=["md", "json", "csv", "bibtex", "bundle", "html", "txt", "zip"])
    p.add_argument("--out", default=None)

    p = sub.add_parser("serve", help="Run the NEXUS server (from backend/)")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8000)
    return parser


def main(argv: list[str] | None = None, client: NexusApiClient | None = None) -> int:
    args = build_parser().parse_args(argv)
    owns_client = client is None
    client = client or NexusApiClient(base_url=args.base, api_key=args.key)
    try:
        handler = {
            "health": cmd_health,
            "providers": cmd_providers,
            "run": cmd_run,
            "list": cmd_list,
            "status": cmd_status,
            "export": cmd_export,
            "serve": cmd_serve,
        }[args.command]
        return handler(client, args)
    except NexusApiError as exc:
        print(f"nexus: {exc}", file=sys.stderr)
        return 1
    finally:
        if owns_client:
            client.close()


if __name__ == "__main__":
    raise SystemExit(main())
