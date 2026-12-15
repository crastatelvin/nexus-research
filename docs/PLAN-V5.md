# NEXUS v5 — Detailed Plan & Tracking Checklist

> Audience-first upgrade: local models everywhere, MCP + CLI for other
> agents, professional journalist/RTI/activist-grade writing, incognito
> privacy, real sidebar navigation, premium fluid UI, all download formats.
> Rule for v5: **no placeholder/decorative dead ends — every control works.**

## Audit (v4.0.0 baseline)
- Local models: Ollama only via opt-in env; no auto-discovery of LM Studio /
  vLLM / llama.cpp; no local-model browser in UI.
- MCP/CLI: none. Other agents can only call REST by hand.
- Writing: one neutral scribe voice; demo corpus findings are generic
  governance statements stapled to any question (visible mismatch, e.g.
  fasting → "evidence owner" findings). No report styles/audiences.
- Privacy: no incognito; queries/results persist in SQLite + caches, history
  global (users mode scopes by account).
- Navigation: topbar-only; run page has its own left rail; no app sidebar,
  no Access/API page; palette lacks Board/Settings entries.
- Exports: md/json/csv/bibtex/bundle(JSON)/print-PDF. No HTML/TXT/ZIP.
- UI polish: strong base, but no page transitions, no nav active states,
  mobile topbar crowded (fixed dot-chip), several hover-only affordances.

## Phase 5.1 — Local model support (discovery + presets + UI)
- [x] Startup scan (`NEXUS_LOCAL_MODEL_SCAN`, default on): parallel probe of
      Ollama :11434, LM Studio :1234, vLLM :8000, llama.cpp :8080
      (`/v1/models`); auto-register healthy endpoints as providers
      (priority 40+, first advertised model, per-agent overrides preserved)
- [x] Env presets: `LMSTUDIO_BASE_URL`, `VLLM_BASE_URL`, `LLAMACPP_BASE_URL`,
      `OLLAMA_HOST` register even without scan hits / model lists
- [x] `GET /api/providers` marks `local: true` for loopback bases; Settings
      gains a "Local models" section listing discovered locals + their
      advertised models (from the test flow) and Test buttons
- [x] Ollama native-config friendliness: base URL normalization (`/v1`)
- [x] Tests: scan parser against fake transports (found/not-found/malformed),
      preset registration from env

## Phase 5.2 — MCP server + CLI (for other agents)
- [x] `backend/nexus/mcp_server.py`: stdio JSON-RPC MCP server
      (initialize, ping, tools/list, tools/call) — no new deps (httpx sync)
  - tools: `nexus_research` (start + optional wait), `nexus_run_status`,
    `nexus_run_result`, `nexus_list_runs`, `nexus_export`, `nexus_providers`,
    `nexus_health`
  - auth via `NEXUS_API_KEY` env / `NEXUS_API_BASE` (default 127.0.0.1:8000)
- [x] `backend/nexus/cli.py`: `python -m nexus.cli {health,providers,run,list,status,export}`
      with `--wait`, `--format`, `--out`; exit codes reflect failures
- [x] Tests: MCP handshake + tools/list/call against a stub API client;
      CLI parser + a run/status round-trip against TestClient-backed stub
- [ ] Access page (`#/access`) with copyable MCP config (Claude Code/Cursor)
      and CLI examples bound to the actual origin/path

## Phase 5.3 — Professional writing engine + audience styles
- [x] `RunOptions.report_style`: `analytical | investigative | rti | briefing`
      - investigative: nut-graf lede, evidence-strength grading, "what would
        change this conclusion", source-waterfall
      - rti: records/information sought, custodian mapping, draft-ready
        request points, exemption-risk notes (generic, jurisdiction-neutral)
      - briefing: problem → evidence → stakes → demands/recommendations,
        activist/policy voice, risks & safeguards
- [x] Scribe prompts per style (live) + deterministic fallbacks per style;
      demo report adapts headings/lede per style
- [x] Demo corpus rewritten topic-aware: findings statements are generated
      from the question topic across 8 professional angles
      (effectiveness, magnitude/replication, cost, risks, adoption,
      measurement, governance, standards) — no more governance boilerplate
      stapled onto unrelated questions
- [x] Report UI upgrade: numbered sections, drop-cap lede, callout boxes
      (gaps/limitations), verdict/confidence ribbon, source-quality badges
      (peer-reviewed / official / practitioner heuristics by domain)
- [x] Composer: report-style select (hero + compact), persisted choice
- [x] Tests: style reaches scribe prompt (fake LLM capture), demo findings
      mention the topic, fallback sections per style present

## Phase 5.4 — Incognito / under-the-radar privacy
- [x] `RunOptions.incognito` + `runs.incognito` column (migration-safe)
- [x] Incognito runs: excluded from history/board/projects/lists always;
      hot-cache bypass for search engines (`options.incognito` → ttl 0 path
      for aggregator-cached engines); auto-purge 15 min after terminal
      (housekeeping), purge-on-boot, purge-on-shutdown; shown with an
      incognito badge + countdown hint while viewing
- [x] Composer incognito toggle (hero + rail) with plain-language explanation
- [x] Privacy notes on Access page (what persists, what doesn't, JWT-free)
- [x] Tests: incognito run absent from list, present via direct GET,
      purge removes it, normal runs unaffected

## Phase 5.5 — Sidebar navigation + premium fluid UI/UX
- [x] App sidebar (desktop): brand, New research, Runs board, History,
      Settings (Providers), MCP & CLI (Access), collapse-to-icons toggle
      (persisted), active-route pill with spring slide, user/login + theme
      at foot; slim topbar retained inside main for status/actions
- [x] Mobile: hamburger → glass drawer sidebar; <=660px keeps dot-chip fix
- [x] Page transitions: keyed route fade/rise; micro-interactions
      (button press scale, card sheen already, skeleton shimmer, toast spring,
       stage-complete check pop, swarm avatar pulse already)
- [x] Command palette: add Board/Settings/Access/New entries
- [x] Icon audit: consistent stroke set, new icons (sidebar, key, terminal,
      shield/eye-off, map-pin style where needed), no emoji in UI chrome
- [x] App tests: sidebar renders nav + active state; access page renders
      MCP snippet; palette opens board

## Phase 5.6 — Real download formats everywhere
- [x] `export.py`: `to_html` (standalone styled document), `to_text`,
      `to_zip` (md+json+csv+bib+html+sources.json in one archive)
- [x] API: `format=html|txt|zip` (+ bundle stays JSON snapshot for import)
- [x] Report tab buttons: Markdown, HTML, TXT, JSON, CSV, BibTeX, ZIP, Bundle, PDF
- [x] Tests: html contains title+sections escaped, txt plain, zip members

## Phase 5.7 — Final verification & docs
- [x] Full suites green (backend + frontend), build clean, bundle size reported
- [x] Live smokes: local-provider scan endpoint, MCP tools/list via stdio pipe,
      CLI run against the live server (demo), incognito lifecycle, share link,
      mobile/desktop screenshots (sidebar, access, report)
- [x] README/ARCHITECTURE-V5 delta + version bump 4.1.0, tracking completion

## Deferred (unchanged)
JS-render fetch tier · OAuth · Postgres · scheduled runs/webhooks ·
cookie-vault authenticated fetch · native DOCX (HTML covers the need)


---

## Final status (v5 / 4.1.0)
- Phases 5.1–5.7 implemented, each committed + pushed separately.
- Backend 60+ tests · Frontend 30 tests · build clean (~89 KB JS gzip).
- Live-verified: local discovery (stub Ollama), CLI run (investigative),
  MCP stdio handshake + tools, incognito lifecycle, sidebar/access/report
  screenshots desktop + mobile.
- Still pending operator action: real provider key → PROVIDER-TEST-RESULTS.
- Deferred: JS-render tier, OAuth, Postgres, scheduling/webhooks, DOCX.
