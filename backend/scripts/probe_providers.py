#!/usr/bin/env python3
"""Probe every configured LLM provider: reachability, models, tiny JSON smoke.

Usage (from backend/):
  ../.venv/bin/python scripts/probe_providers.py [--timeout 10] [--json]

Exit code 0 only if at least one provider fully passes. Keys are never printed.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx  # noqa: E402

from nexus.config import Settings  # noqa: E402
from nexus.llm import LLMRouter  # noqa: E402


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="emit JSON results")
    args = parser.parse_args()

    settings = Settings.from_env()
    if not settings.providers:
        print("No providers configured. Set NEXUS_PROVIDERS or a *_API_KEY env var.")
        return 2

    async with httpx.AsyncClient(http2=True, follow_redirects=True) as client:
        router = LLMRouter(settings, client)
        results = []
        for provider in settings.providers:
            results.append(await router.test_provider(provider.name))

    if args.json:
        print(json.dumps(results, indent=2))
    else:
        for r in results:
            mark = "OK " if r.get("ok") else "FAIL"
            line = f"[{mark}] {r['name']} ({r.get('kind')}) {r.get('model')}"
            if r.get("test"):
                line += f" · {r['test']['latency_ms']}ms · models={r.get('models_count')}"
            elif r.get("error"):
                line += f" · {r['error']}"
            print(line)
            if r.get("models_sample"):
                print(f"       models: {', '.join(r['models_sample'][:5])}")

    return 0 if any(r.get("ok") for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
