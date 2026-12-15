# NEXUS v5 — delta over ARCHITECTURE-V4.md

## Local models (§5.1)
- Startup discovery (`discover_local_providers` in `llm.py`, gated by
  `NEXUS_LOCAL_MODEL_SCAN`): parallel `/v1/models` probes of Ollama :11434,
  LM Studio :1234, vLLM :8000, llama.cpp :8080. Answering runtimes register
  with their first advertised model, priority 40+, prompt-driven JSON.
  Explicit config always wins over discovery.
- Env presets: `LMSTUDIO_BASE_URL/MODEL`, `VLLM_BASE_URL/MODEL`,
  `LLAMACPP_BASE_URL/MODEL`, `OLLAMA_HOST`. Provider status carries
  `local: bool`; Settings UI groups Cloud vs Local with Test-to-discover.

## MCP + CLI (§5.2)
- `backend/nexus/mcp_server.py`: stdio JSON-RPC MCP server (no new deps).
  Tools: `nexus_research` (start/wait → summary), `nexus_run_status`,
  `nexus_run_result`, `nexus_list_runs`, `nexus_export`, `nexus_providers`,
  `nexus_health`. Talks to REST via `NEXUS_API_BASE`/`NEXUS_API_KEY`.
- `backend/nexus/cli.py`: `python -m nexus.cli {health,providers,run,list,status,export,serve}`
  sharing the same sync `NexusApiClient`. Access page (`#/access`) serves
  copyable MCP config + CLI examples bound to the live origin.

## Writing engine (§5.3)
- `RunOptions.report_style`: `analytical | investigative | rti | briefing`.
  `STYLE_GUIDES` in `agents.py` carries per-style system+task contracts into
  SCRIBE (live), `_report_fallback`, and `DemoEngine.report`.
- Demo corpus rewritten topic-aware: findings are generated from the
  question topic across 8 evidence angles; styles change lede, title,
  conclusion posture and recommendations (RTI items records-to-request).
- Report UI: numbered sections (CSS counters), drop-cap lede, verdict
  ribbon (confidence/coverage/domains), limitations callout, source-quality
  badges from `sourceQuality()` heuristics in `format.js`.

## Incognito (§5.4)
- `runs.incognito` (migration-safe). Incognito runs are excluded from
  lists/counts/projects, bypass the shared search cache
  (`Engine.cached` short-circuit), and are purged: terminal runs >15 min by
  housekeeping, everything incognito on boot and shutdown.
  Direct GET works while the run lives. Composer toggle is never persisted
  on; run page shows an "incognito · not saved" badge.
- Honest limit: the HTTP fetch cache stores public pages keyed by URL
  (not questions) — incognito bypasses the *search* cache where queries live.

## Navigation & motion (§5.5)
- App shell: persistent glass `Sidebar` (New research / Runs board / History /
  Providers / MCP & CLI, runtime status, user/theme/search/collapse foot,
  persisted icon-collapse) + slim main column. Desktop topbar retired
  (sidebar carries its actions); mobile keeps the topbar with a hamburger
  drawer. Active-route pill, button press springs, skeleton shimmer,
  stage-complete pop, keyed route transitions.
- Command palette base commands actually navigate now (were dead) plus
  Board/Settings/Access entries.

## Exports (§5.6)
`format=html` (standalone styled brief with evidence-ledger table +
verdict colours), `format=txt` (plain-text brief), `format=zip`
(md+html+txt+json+csv+bib+sources.json). Report tab offers 9 downloads.

## Verified in v5
53+ backend tests, 30 frontend tests; live smokes: stub-Ollama discovery
(`discovered local provider(s): ollama` + provider listed available),
CLI health/providers/run (investigative style), MCP stdio initialize +
tools/list pipe, incognito hidden/purge lifecycle, sidebar/access/tor
screenshots desktop+mobile, zero console errors.
