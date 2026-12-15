<div align="center">

<img src="docs/images/nexus-logo.png" alt="NEXUS Research logo" width="180"/>

### A Multi-Agent AI Research Workspace — Watch Five Agents Turn a Question Into a Verified Brief

[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115%2B-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![React](https://img.shields.io/badge/React-19.x-61DAFB?style=for-the-badge&logo=react&logoColor=black)](https://react.dev/)
[![Vite](https://img.shields.io/badge/Vite-8.x-646CFF?style=for-the-badge&logo=vite&logoColor=white)](https://vitejs.dev/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green?style=for-the-badge)](LICENSE)

<br/>

> **NEXUS Research v5** is a full-stack multi-agent research platform. A deterministic five-stage spine (SCOUT → ANALYST → VERIFIER → CRITIC → SCRIBE) is augmented by a **swarm of ReAct researcher agents** that fan out across surface, academic, code, community and onion tiers — then every quote is verified against its source before it reaches the brief. All major LLM provider kinds (OpenAI-compatible, Anthropic, Gemini, Cohere, Azure) **plus auto-discovered local models** (Ollama/LM Studio/vLLM/llama.cpp), accounts with login/logout, queued parallel runs, projects, share links, **incognito privacy runs**, **MCP server + CLI for other agents**, journalist/RTI/activist report styles, and Docker deployment included.

<br/>

![Multi-Agent](https://img.shields.io/badge/Agents-SCOUT%20%7C%20ANALYST%20%7C%20VERIFIER%20%7C%20CRITIC%20%7C%20SCRIBE-f3b44f?style=for-the-badge) ![Verified Quotes](https://img.shields.io/badge/Quote_Verification-Deterministic-5aa6ff?style=for-the-badge) ![Lightweight](https://img.shields.io/badge/Frontend-78KB_gzip-b189ff?style=for-the-badge)

</div>

---

## Table of Contents

- [Overview](#overview)
- [What's new in v4](#whats-new-in-v4)
- [Features](#features)
- [Architecture](#architecture)
- [Tech Stack](#tech-stack)
- [Quick Start](#quick-start)
- [Usage](#usage)
- [The Five Agents](#the-five-agents)
- [Search Tiers & Engines](#search-tiers--engines)
- [API Reference](#api-reference)
- [Configuration](#configuration)
- [Running Modes](#running-modes)
- [Testing](#testing)
- [Security Notes](#security-notes)

Detailed design: [`docs/ARCHITECTURE-V5.md`](docs/ARCHITECTURE-V5.md) (deltas over V4/V3) · Plans & tracking: [`docs/PLAN-V4.md`](docs/PLAN-V4.md), [`docs/PLAN-V5.md`](docs/PLAN-V5.md)

---

## Overview

NEXUS turns a plain-English question into a structured, cited executive brief — and shows its work at every step. Instead of one opaque LLM call, the pipeline decomposes the question, searches five evidence tiers in parallel, reads and indexes the pages, extracts findings, **verifies each quote verbatim against its source**, attacks the result adversarially, and only then writes the brief.

- Enter a question, pick a **depth** (quick / standard / deep / exhaustive), select **evidence tiers**, choose a **mode** (auto / live / demo)
- Watch the **five-stage rail** and live trace animate as each agent works (SSE, resumable)
- Inspect **Overview / Evidence / Sources / Report / Metrics** tabs — citations are clickable in both directions
- Export as **Markdown, JSON, CSV, BibTeX**, or print/PDF from the browser
- Run **fully offline in demo mode** — deterministic synthetic evidence through the real verifier, no API key required

---

## What's new in v5


| v4 | v5 |
|---|---|
| Local models manual (Ollama env only) | **Auto-discovery** of Ollama/LM Studio/vLLM/llama.cpp at startup + Local section in Settings |
| REST only | **MCP server + CLI** (`nexus_research` tool etc.) — other agents can run verified research natively |
| One neutral writing voice, generic demo text | **Writing engine**: analytical / investigative / RTI-ready / advocacy-briefing styles; topic-aware professional demo corpus; numbered report sections, verdict ribbon, source-quality badges |
| Everything persisted | **Incognito runs**: hidden from history, cache-bypassing, auto-purged |
| Topbar navigation | **Glass sidebar** (collapsible, mobile drawer), Access page, page transitions + micro-motion |
| md/json/csv/bib/bundle/print | + **HTML, TXT, ZIP-all** — nine real download formats |

| v3 | v4 |
|---|---|
| OpenAI-compatible providers only, no test harness | **All provider kinds** (Anthropic, Gemini, Cohere, Azure + OpenAI-compat) with adapter layer, `/api/providers` test endpoint, probe CLI, Settings UI |
| Shared bearer key, global runs | **Accounts**: register/login/logout, server-side sessions, per-user ownership (modes: off/shared/users) |
| One run at a time in UI, 429 past cap | **Queue + batch + runs board + compare**, projects/tags, bundle import/export, follow-up lineage, share links |
| 5 default engines, stub onion tier | **12 runtime engines** (OpenAlex, Crossref, Semantic Scholar, Europe PMC, Mojeek, GitLab, Stack Exchange, Bing…), Tor status endpoint, citation provenance (accessed_at + Wayback snapshot + quote offsets) |
| Fixed pipeline only | **Swarm layer**: parallel ReAct workers with search/fetch/retrieve tools + supervisor handoffs over a shared blackboard |
| Manual uvicorn/npm | **Docker** multi-stage image + compose (optional Tor/SearXNG sidecars) |

| v1/v2 | v3 (`v3-liquid` branch) |
|---|---|
| 4 agents, WebSocket, ReactFlow graph, Tailwind, axios, framer-motion, jspdf | 5 stages, SSE with replay/resume, custom Liquid Glass CSS, **React only** (252 KB JS / 78 KB gzip) |
| DuckDuckGo scraping only | 10 engine adapters across 5 tiers (surface / academic / code / community / onion), RRF fusion, domain-quality priors |
| GPT/Groq SDKs, ~12k token budget | Raw-`httpx` OpenAI-compatible client: priority failover, circuit breaker, JSON repair, per-run token ledger, depth budgets 9k–130k |
| LLM-judged quality | **Deterministic verification**: quote grounding, coverage, multi-domain agreement — computed in code, never by a model |
| Ad-hoc scraping | Politeness layer: robots.txt + crawl-delay, per-host rate/concurrency caps, SSRF guard, streaming byte caps, ETag cache |
| PDF via jspdf | Print stylesheet + MD/JSON/CSV/BibTeX exports |

---

## Features

| Feature | Description |
|---|---|
| 🔎 **SCOUT** | Decomposes the question into orthogonal sub-questions (LLM-planned, heuristic fallback), fans out across all selected tiers concurrently, fetches + extracts pages, dedupes by simhash, enforces per-domain diversity |
| 📚 **ANALYST** | Chunks every readable page, builds a hybrid BM25 + embedding index, retrieves evidence per sub-question, extracts findings with quotes |
| ✅ **VERIFIER** | Locates every quote in its cited source (normalized exact match). Supported / partial / unsupported verdicts feed coverage + confidence |
| 🧑‍⚖️ **CRITIC** | Adversarial review: logical flaws, missing perspectives, bias risks, overstatements. Confidence is *calibrated against measured grounding*, not vibes |
| ✍️ **SCRIBE** | Cited brief: executive summary, background, analysis, key findings, critical perspectives, recommendations, limitations, conclusion. Degrades to a labelled deterministic fallback when evidence or budget runs out |
| 🎛️ **Depths** | quick (4 sources) → exhaustive (22 sources, 130k token budget), each with its own deadline |
| 🌐 **5 tiers** | Surface web, academic, code, community, onion (Tor) — independently selectable per run |
| ⚡ **Resilient streaming** | SSE with `Last-Event-ID` resume, jittered reconnect, polling fallback; connection state always visible in the top bar |
| 🪟 **Liquid Glass UI** | Apple-style glass in dark *and* light, specular rims, ⌘K command palette, keyboard-navigable tabs, reduced-motion + print support, fully responsive |

---

## Architecture

```
question
  → SCOUT     plan → fan-out search (5 tiers) → fetch/extract → dedupe
  → ANALYST   chunk → hybrid index (BM25 + embeddings) → retrieve → findings
  → VERIFIER  quote grounding → coverage / agreement / domain diversity
  → CRITIC    adversarial review → calibrated confidence
  → SCRIBE    cited brief (honest fallbacks) → exports
```

- **Backend:** `backend/nexus/` package — `config`, `models`, `db` (SQLite/WAL), `events` (bus), `llm`, `net` (the only network-touching module), `search`, `crawl`, `rag`, `agents`, `orchestrator`, `demo`, `export`, `api`. FastAPI serves the built frontend from `frontend/dist`, so a single process is the whole deployment.
- **Frontend:** React 19 + Vite, hash router, one external store (`useSyncExternalStore`), pure derivations for stage/progress. No router/state/CSS/icon libraries.

Full details, data model and network policy: **[docs/ARCHITECTURE-V3.md](docs/ARCHITECTURE-V3.md)**.

---

## Tech Stack

- **Backend:** Python 3.11+, FastAPI, Pydantic v2, `httpx` (HTTP/2 + SOCKS), BeautifulSoup, SQLite (stdlib). No vendor LLM SDKs.
- **Frontend:** React 19, Vite 8, hand-written Liquid Glass CSS (~2.4k lines). Dev deps only for tests/lint.
- **Fonts:** self-hosted variable fonts (Inter, Newsreader, JetBrains Mono) — no CDN.

---

## Quick Start

### Prerequisites
- Python 3.11+
- Node 20+

### Backend

```bash
cd backend
python3 -m venv ../.venv
../.venv/bin/pip install -r requirements.txt
cp .env.example .env        # optional — demo mode works with no config at all
../.venv/bin/python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

### Frontend (dev)

```bash
cd frontend
npm install
npm run dev                  # http://localhost:5173 (proxies /api to :8000)
```

### Single-process (production-style)

```bash
cd frontend && npm run build # → frontend/dist
cd ../backend && ../.venv/bin/python -m uvicorn main:app --port 8000
# http://127.0.0.1:8000 — API + UI from one process
```

Or with Docker (app + optional Tor/SearXNG sidecars):

```bash
docker compose --profile tor up --build   # http://localhost:8000
```

Open the app, ask a question, press **Run research**. With no provider
configured, `auto` mode resolves to **demo** automatically (deterministic,
offline, clearly badged).

---

## Usage

1. **Ask** — type a research question on the landing page. Press ⌘↵ to launch.
2. **Configure** — depth (sources/queries/budget), tiers (surface/academic/code/community/onion), mode (auto/live/demo).
3. **Watch** — the stage rail and live trace stream each agent's progress; cancel anytime.
4. **Verify** — Overview shows grounding coverage and confidence; Evidence lists every finding with its quote and verdict; Sources shows where each quote came from. Click `[S1]` anywhere to jump to the source.
5. **Export** — Report tab → Markdown / JSON / CSV / BibTeX / PDF (print).

⌘K opens the command palette (tabs, exports, cancel, theme, recent runs).

---

## The Five Agents

| Agent | Job | Failure behaviour |
|---|---|---|
| **SCOUT** | Plan → search all tiers → fetch & extract → dedupe → diversity-select | Heuristic queries if planning fails; hard error only if *zero* sources survive |
| **ANALYST** | Chunk → hybrid index → retrieve → extract findings + synthesis | Template synthesis fallback, labelled |
| **VERIFIER** | Quote grounding (deterministic) → coverage, agreement, domains | Never fails soft: unverifiable quotes are marked `unsupported`, counted, and surfaced |
| **CRITIC** | Adversarial review → calibrated confidence | Deterministic critique fallback fed with the *measured* verification numbers |
| **SCRIBE** | Cited brief from verified findings | Deterministic fallback brief assembled from findings — never a silent empty report |

---

## Search Tiers & Engines

| Tier | Engines | Key needed? |
|---|---|---|
| surface | duckduckgo, wikipedia, searxng, brave, tavily | No for DDG/Wikipedia; SearXNG needs a URL, Brave/Tavily need API keys |
| academic | arxiv | No |
| code | github | No (token raises rate limits) |
| community | hackernews | No |
| onion | ahmia (index) + Tor proxy (fetch) | Tor only for fetching `.onion` pages |
| academic+ | openalex, crossref, semanticscholar, europepmc | No |
| code+ | gitlab | No |
| community+ | stackexchange | No |
| surface+ | mojeek, bing | Bing needs a key |

Default set (12 engines incl. the deep-web DB connectors above) works
with **zero keys**. Results are canonicalised (tracking params stripped),
fused with reciprocal-rank fusion, weighted by tier + domain-quality priors,
and diversity-selected (max 3/domain by default).

---

## API Reference

| Route | Description |
|---|---|
| `GET /api/health` | Status, version, provider availability, run counts |
| `GET /api/config` | Public config: depths, tiers, engines, flags |
| `GET /api/metrics` | HTTP/LLM stats, subscribers, uptime |
| `POST /api/runs` | Create a run → `202 {run_id, status}` |
| `GET /api/runs?limit=&status=` | Run summaries |
| `GET /api/runs/{id}` | Full run incl. result |
| `DELETE /api/runs/{id}` | Cancel + delete |
| `POST /api/runs/{id}/cancel` | Cooperative cancel |
| `GET /api/runs/{id}/events` | SSE stream (`Last-Event-ID` resume supported) |
| `GET /api/runs/{id}/events.json?after=` | Event replay |
| `GET /api/runs/{id}/export?format=md\|json\|csv\|bibtex` | Download brief |

Run creation payload:

```json
{ "question": "Does intermittent fasting improve metabolic health?",
  "depth": "standard", "mode": "auto",
  "tiers": ["surface", "academic", "code", "community"] }
```

Legacy aliases (`POST /research`, `GET /research/{id}`, `GET /latest`,
`GET /status`, `/ws`) are preserved for compatibility.

---

## Configuration

Copy `backend/.env.example` to `backend/.env`. Highlights:

| Variable | Default | Purpose |
|---|---|---|
| `NEXUS_PROVIDERS` | — | JSON array of OpenAI-compatible providers (priority, per-agent models) |
| `GROQ_API_KEY` / `NEXUS_LLM_*` | — | Legacy single-provider config |
| `NEXUS_ENGINES` | `duckduckgo,wikipedia,arxiv,hackernews,github` | Enabled search engines |
| `NEXUS_TOR_PROXY` | — | e.g. `socks5://127.0.0.1:9050` — enables `.onion` fetching |
| `NEXUS_SEARXNG_URL`, `BRAVE_API_KEY`, `TAVILY_API_KEY`, `GITHUB_TOKEN` | — | Optional engines |
| `NEXUS_API_KEY` | — | Require bearer auth on the API |
| `NEXUS_DEFAULT_DEPTH` | `standard` | Default run depth |
| `NEXUS_RESPECT_ROBOTS` | `true` | Honour robots.txt incl. crawl-delay |
| `NEXUS_ALLOW_PRIVATE_NETWORKS` | `false` | Dev-only escape hatch for the SSRF guard |

---

## Running Modes

- **`auto`** (default) — live models when a provider is healthy, demo otherwise. Local providers are probed at startup; an unreachable one is marked down immediately so runs don't burn retries.
- **`live`** — requires a reachable provider; rejected up front otherwise.
- **`demo`** — deterministic synthetic corpus (question-seeded) pushed through the *real* chunker, verifier, critic and exporter. Useful for demos, CI, and UI development with zero network.

---

## Testing

```bash
# Backend (60+ tests)
cd backend && ../.venv/bin/python -m pytest tests -q

# Frontend (30 tests)
cd frontend && npm test
```

Backend tests cover the API contract (create/stream/cancel/export, legacy
routes) and units (URL canonicalisation, extraction, robots matching, citation
sanitisation, quote verification, demo determinism, LLM JSON repair). Frontend
tests cover the store's stream lifecycle, event derivations, formatting, and
landing/palette/run-route rendering.

---

## Security Notes

- **SSRF guard:** private, loopback, link-local and reserved destinations are
  refused — including after redirects. `.onion` is refused unless Tor is
  configured. Only `http(s)` schemes are fetched.
- **Politeness:** robots.txt honoured (longest-match, crawl-delay), per-host
  concurrency + pacing caps, streaming byte caps on every response.
- **Hardening (env-gated):** bearer auth, per-IP rate limiting, body-size cap,
  request IDs, `nosniff` headers, CORS allow-list. `/api/health` stays open for
  probes.
- **Demo data is synthetic** and labelled as such in the UI and in every export.
- Secrets live only in `backend/.env` (git-ignored); never commit keys.

---

## Project Structure

```
backend/
  main.py            ASGI entrypoint (create_app)
  nexus/             config · models · db · events · llm · net · search
                     crawl · rag · agents · orchestrator · demo · export · api
  tests/             API + unit tests
  .env.example       annotated configuration reference
frontend/
  src/
    lib/             api · sse · store · derive · format · router (+ tests)
    components/      TopBar · Composer · StageRail · Tabs · Overview · Evidence
                     Sources · ReportView · MetricsView · CommandPalette · …
    pages/           LandingPage · RunPage · HistoryPage
    styles/          liquid.css (design system) · fonts.css + vendored fonts
  vite.config.js     dev proxy /api + /ws → :8000
docs/
  ARCHITECTURE-V3.md full design doc
```

---

Contributions welcome — run both test suites before opening a PR.
