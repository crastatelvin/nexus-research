<div align="center">

<img src="docs/images/nexus-logo.png" alt="NEXUS Research logo" width="180"/>

# NEXUS Research

### Multi-agent research with a ReAct swarm — every claim quote-verified before it reaches the brief

[![Stars](https://api.gitlytics.dev/api/badge/crastatelvin/nexus-research/stars.svg?variant=glass&theme=gitlytics-dark&shape=pill&label_color=18202f&value_color=2f6fed)](https://github.com/crastatelvin/nexus-research/stargazers)
[![Engines](https://api.gitlytics.dev/api/badge/static.svg?label=search_engines&message=17&color=blue&variant=glass&theme=gitlytics-dark&shape=pill&label_color=18202f&value_color=2f6fed)](https://github.com/crastatelvin/nexus-research)
[![Tests](https://api.gitlytics.dev/api/badge/static.svg?label=tests&message=98_passing&color=green&variant=glass&theme=gitlytics-dark&shape=pill&label_color=18202f&value_color=2f6fed)](https://github.com/crastatelvin/nexus-research)
[![Version](https://api.gitlytics.dev/api/badge/static.svg?label=version&message=4.1.0&color=purple&variant=glass&theme=gitlytics-dark&shape=pill&label_color=18202f&value_color=2f6fed)](https://github.com/crastatelvin/nexus-research/releases)
[![License](https://api.gitlytics.dev/api/badge/static.svg?label=license&message=MIT&color=green&variant=glass&theme=gitlytics-dark&shape=pill&label_color=18202f&value_color=2f6fed)](LICENSE)

<br/>

<img src="https://api.gitlytics.dev/api/badge/static.svg?label=Python&message=3.11%2B&logo=python&variant=glass&theme=gitlytics-dark&shape=pill&label_color=18202f&value_color=2f6fed" height="28" alt="Python 3.11%2B"/>
<img src="https://api.gitlytics.dev/api/badge/static.svg?label=FastAPI&message=0.115%2B&logo=fastapi&variant=glass&theme=gitlytics-dark&shape=pill&label_color=18202f&value_color=2f6fed" height="28" alt="FastAPI 0.115%2B"/>
<img src="https://api.gitlytics.dev/api/badge/static.svg?label=React&message=19&logo=react&variant=glass&theme=gitlytics-dark&shape=pill&label_color=18202f&value_color=2f6fed" height="28" alt="React 19"/>
<img src="https://api.gitlytics.dev/api/badge/static.svg?label=Vite&message=8&logo=vite&variant=glass&theme=gitlytics-dark&shape=pill&label_color=18202f&value_color=2f6fed" height="28" alt="Vite 8"/>
<img src="https://api.gitlytics.dev/api/badge/static.svg?label=SQLite&message=3&logo=sqlite&variant=glass&theme=gitlytics-dark&shape=pill&label_color=18202f&value_color=2f6fed" height="28" alt="SQLite 3"/>
<img src="https://api.gitlytics.dev/api/badge/static.svg?label=Docker&message=supported&logo=docker&variant=glass&theme=gitlytics-dark&shape=pill&label_color=18202f&value_color=2f6fed" height="28" alt="Docker supported"/>
<img src="https://api.gitlytics.dev/api/badge/static.svg?label=MCP&message=stdio&logo=mcp&variant=glass&theme=gitlytics-dark&shape=pill&label_color=18202f&value_color=2f6fed" height="28" alt="MCP stdio"/>
<img src="https://api.gitlytics.dev/api/badge/static.svg?label=Ollama&message=local&logo=ollama&variant=glass&theme=gitlytics-dark&shape=pill&label_color=18202f&value_color=2f6fed" height="28" alt="Ollama local"/>
<img src="https://api.gitlytics.dev/api/badge/static.svg?label=GitHub&message=repo&logo=github&variant=glass&theme=gitlytics-dark&shape=pill&label_color=18202f&value_color=2f6fed" height="28" alt="GitHub repo"/>

**🌐 Live:** https://nexus-research-crastatelvin.fly.dev — register, add your own key (BYOK) in Settings, run research.

> **NEXUS turns a question into a cited, verified brief.** A deterministic five-stage spine
> (SCOUT → ANALYST → VERIFIER → CRITIC → SCRIBE) is augmented by a **swarm of ReAct researcher
> agents** that fan out across surface, academic, code, community and onion tiers. Every quote is
> checked verbatim against its source; confidence is calibrated against *measured* grounding —
> never vibes. Built for journalists, RTI workers, activists and analysts who need evidence they
> can defend.

</div>

---

## Contents

- [Screenshots](#screenshots)
- [Features](#features)
- [Architecture](#architecture)
- [Quick start](#quick-start)
- [Agent styles & report styles](#agent-styles--report-styles)
- [Providers & local models](#providers--local-models)
- [Search tiers & engines](#search-tiers--engines)
- [MCP & CLI](#mcp--cli)
- [Accounts, privacy & incognito](#accounts-privacy--incognito)
- [Exports](#exports)
- [API reference](#api-reference)
- [Configuration](#configuration)
- [Security model](#security-model)
- [Testing](#testing)
- [Project structure](#project-structure)

---

## Screenshots

| Landing (dark) | Live run workspace (Bynara · muse-ember) |
|---|---|
| <img src="docs/screenshots/v5/landing.png" alt="NEXUS landing page with sidebar, swarm/pipeline and report-style controls" width="100%"/> | <img src="docs/screenshots/v5/run-live.png" alt="Live standard-depth run: 100% grounding, real ReAct swarm handoffs" width="100%"/> |

| Live investigative report | Live evidence ledger |
|---|---|
| <img src="docs/screenshots/v5/report-live.png" alt="Live investigative brief with verdict ribbon" width="100%"/> | <img src="docs/screenshots/v5/evidence-live.png" alt="Live findings with supported verdicts and quotes" width="100%"/> |

| Live sources (archive + provenance) | Runs board |
|---|---|
| <img src="docs/screenshots/v5/sources-live.png" alt="Live sources with archive snapshots and quality badges" width="100%"/> | <img src="docs/screenshots/v5/board.png" alt="Runs board with parallel workstreams" width="100%"/> |

| Provider test (real healthy result) | MCP server config |
|---|---|
| <img src="docs/screenshots/v5/settings-live.png" alt="Bynara provider healthy: 46 models listed after a live test" width="100%"/> | <img src="docs/screenshots/v5/access-mcp.png" alt="MCP server configuration for other agents" width="100%"/> |

| CLI examples | Access page (full) |
|---|---|
| <img src="docs/screenshots/v5/access-cli.png" alt="CLI examples" width="100%"/> | <img src="docs/screenshots/v5/access.png" alt="MCP, CLI and API access page" width="100%"/> |

| Sign in | Landing (light) |
|---|---|
| <img src="docs/screenshots/v5/login.png" alt="Sign in page" width="100%"/> | <img src="docs/screenshots/v5/landing-light.png" alt="Landing page in light theme" width="100%"/> |

> Captured from a real live standard-depth investigative run against
> **Bynara Router (`muse-ember-1.1-free`)**: 6/6 quotes verbatim-verified,
> 100% grounding coverage — see [`docs/PROVIDER-TEST-RESULTS.md`](docs/PROVIDER-TEST-RESULTS.md).

---

## Features

| Area | Highlights |
|---|---|
| 🔎 **Verified pipeline** | SCOUT → ANALYST → VERIFIER → CRITIC → SCRIBE; quote grounding is deterministic code, coverage/agreement computed — confidence calibrated against measurement |
| 🐝 **Swarm mode (default)** | Parallel ReAct researchers (search → fetch → retrieve → handoff) over a shared blackboard, per-run selectable vs fixed Pipeline |
| ✍️ **Audience writing styles** | Analytical · **Investigative** (journalists) · **RTI-ready** (records-to-request) · **Public-interest briefing** (activists) |
| 🌐 **17 search engines, 5 tiers** | Surface, academic (arXiv, OpenAlex, Crossref, Semantic Scholar, Europe PMC), code (GitHub, GitLab), community (Hacker News, Stack Exchange), onion (Ahmia + Tor fetch) |
| 🧩 **Every provider kind** | OpenAI-compatible, Anthropic, Gemini, Cohere, Azure — plus **auto-discovered local models** (Ollama, LM Studio, vLLM, llama.cpp) |
| 🔌 **MCP server + CLI** | Other agents drive NEXUS via `nexus_research` and 6 sibling tools; full CLI for terminals/scripts |
| 👤 **Accounts** | Register/login/logout, server-side revocable sessions, per-user ownership (modes: `users` default-on, `shared`, `off`) |
| 🕶️ **Incognito runs** | Hidden from history, search-cache bypass, auto-purged after 15 min |
| ⚡ **Parallel research** | DB queue, batch launches, live runs board, compare view, follow-up lineage, projects |
| 📥 **9 download formats** | Markdown, HTML, TXT, JSON, CSV, BibTeX, ZIP-all, importable Bundle, print-PDF |
| 🪟 **Liquid Glass UI** | Sidebar navigation, ⌘K palette, dark/light, spring motion, responsive + reduced-motion, **no placeholder UI anywhere** |
| 🐳 **One-command deploy** | Docker multi-stage image + compose with optional Tor/SearXNG sidecars |

---

## Architecture

```mermaid
flowchart LR
    Q[Question] --> SCOUT
    SCOUT --> SWARM[ReAct swarm<br/>search · fetch · retrieve · handoff]
    SWARM --> ANALYST
    SCOUT --> ANALYST
    ANALYST --> VERIFIER[Deterministic<br/>quote grounding]
    VERIFIER --> CRITIC[Adversarial review<br/>calibrated confidence]
    CRITIC --> SCRIBE[Cited brief<br/>4 audience styles]
    SCRIBE --> EXPORT[MD · HTML · TXT · JSON · CSV · BibTeX · ZIP · PDF]
    subgraph ACCESS["Access surfaces"]
        UI[Web UI · SSE]
        MCP[MCP server]
        CLI[CLI]
        REST[REST API]
    end
    MCP --> REST
    CLI --> REST
    UI --> REST
    REST --> PIPELINE
    PIPELINE[5-stage spine + swarm] --> SCRIBE
```

**Backend** (`backend/nexus/`): `config` · `models` · `db` (SQLite/WAL) · `events` (bus + replay) ·
`llm` (failover, breaker, JSON repair, token ledger) · `providers` (wire adapters) ·
`net` (the only network-touching module: pooling, robots, SSRF guard, Tor) · `search` (17 engines, RRF fusion) ·
`crawl` (extraction, chunking, BM25) · `rag` (hybrid index + verifier) · `swarm` (ReAct workers) ·
`agents` · `orchestrator` (queue, budgets, deadlines) · `demo` (deterministic corpus) ·
`export` · `api` (REST + SSE + WS legacy) · `mcp_server` · `cli`.

**Frontend** (`frontend/src/`): React 19 + Vite, **zero runtime deps beyond React**.
External store with SSE resume/reconnect/poll fallback, hash router, hand-written Liquid Glass CSS
(~89 KB JS gzipped), self-hosted variable fonts.

Design docs: [ARCHITECTURE-V3](docs/ARCHITECTURE-V3.md) · [V4](docs/ARCHITECTURE-V4.md) · [V5](docs/ARCHITECTURE-V5.md) · [Plan & tracking](docs/PLAN-V5.md)

---

## Quick start

### Local development

```bash
# Backend
cd backend
python3 -m venv ../.venv
../.venv/bin/pip install -r requirements.txt
cp .env.example .env            # optional — demo mode works with zero config
../.venv/bin/python -m uvicorn main:app --port 8000

# Frontend (separate terminal)
cd frontend
npm install
npm run dev                     # http://localhost:5173
```

Then open the app and **create your account** (first visit lands on sign-up;
the first user becomes admin). Ask a question, pick depth / tiers / agent
style / report style, press **Run research**.

### Docker

```bash
docker compose up --build                    # app only
docker compose --profile tor up --build      # + Tor sidecar (onion fetching)
docker compose --profile searxng up --build  # + SearXNG sidecar
# http://localhost:8000
```

### No key? No problem.

Without any provider configured — or with a local LLM unreachable — `auto`
mode resolves to **demo**: a deterministic synthetic corpus pushed through the
*real* chunker, verifier, critic and exporter. Clearly badged everywhere.

---

## Agent styles & report styles

Choose per run in the composer (persisted), via API, MCP or CLI:

| Agent style | Behaviour |
|---|---|
| **Swarm (ReAct)** *(default)* | Parallel researcher agents per sub-question run observe→act→observe loops with real search/fetch/retrieve tools, sharing a blackboard; handoffs stream into the live Agent Swarm panel. The deterministic spine still runs underneath. |
| **Pipeline** | Fixed five-stage flow only — cheapest, most predictable. |

| Report style | Written for | Signature moves |
|---|---|---|
| Analytical | Decision-makers | Conclusion-first, mechanisms, sequenced next steps |
| Investigative | Journalists | Nut-graf lede, evidence grading, "what would change this conclusion", records to obtain |
| RTI-ready | RTI workers / applicants | Public-vs-custodian-held split, records-to-request itemised by holder, form and period |
| Briefing | Activists / advocates | Problem + stakes first, imperative demands with owners, honest limitations |

---

## Providers & local models

| Kind | Covers | Auth |
|---|---|---|
| `openai` | OpenAI, Groq, OpenRouter, Together, Fireworks, Mistral, DeepSeek, xAI, Perplexity, **Ollama, LM Studio, vLLM, llama.cpp**, local proxies | Bearer |
| `anthropic` | Anthropic Messages API | `x-api-key` + version header |
| `gemini` | Google AI Studio / Vertex (native) | `x-goog-api-key` |
| `cohere` | Cohere v2 Chat | Bearer |
| `azure` | Azure OpenAI deployments | `api-key` + `api-version` |

- **Auto-discovery:** at startup NEXUS probes `localhost:11434/1234/8000/8080`
  and registers whatever answers `/v1/models` (toggle: `NEXUS_LOCAL_MODEL_SCAN`).
- **Env presets:** `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, `COHERE_API_KEY`,
  `AZURE_OPENAI_*`, `LMSTUDIO_*`, `VLLM_*`, `LLAMACPP_*`, `OLLAMA_HOST`, legacy `GROQ_*`.
- **Testing:** Settings → *Test provider* runs reachability + model discovery +
  a tiny JSON generation per endpoint; `python -m nexus.cli providers --test all`
  does the same headlessly. Keys are never returned by the API.
- **Resilience:** priority failover, circuit breaker, retries, JSON repair,
  per-run token budgets (9k–130k by depth) and deadlines.


<img src="docs/screenshots/v5/settings-live.png" alt="Settings page showing the Bynara provider healthy after a live test: 46 models listed" width="100%"/>

---

## Search tiers & engines

| Tier | Engines | Key needed |
|---|---|---|
| surface | duckduckgo, wikipedia, mojeek, searxng*, brave*, tavily*, bing* | `*` only when configured |
| academic | arxiv, openalex, crossref, semanticscholar, europepmc | No |
| code | github, gitlab | No (token raises limits) |
| community | hackernews, stackexchange | No |
| onion | ahmia (index) + Tor proxy (fetch) | Tor for `.onion` fetch only |

Results are URL-canonicalised, fused with reciprocal-rank fusion, weighted by
tier + domain-quality priors, and diversity-selected. Every source carries
retrieval time, content hash and a Wayback snapshot URL; claims carry
character-level quote locators.

---

## MCP & CLI

**MCP (for Claude Code, Cursor, and other agents):**

```json
{
  "mcpServers": {
    "nexus": {
      "command": "python",
      "args": ["-m", "nexus.mcp_server"],
      "cwd": "/absolute/path/to/nexus-research/backend",
      "env": { "NEXUS_API_BASE": "http://127.0.0.1:8000", "NEXUS_API_KEY": "" }
    }
  }
}
```

Tools: `nexus_research` · `nexus_run_status` · `nexus_run_result` ·
`nexus_list_runs` · `nexus_export` · `nexus_providers` · `nexus_health`

**CLI:**

```bash
python -m nexus.cli health
python -m nexus.cli providers --test all
python -m nexus.cli run "Does X cause Y?" --depth deep --wait
python -m nexus.cli run "Q?" --tiers academic,code --report-style rti
python -m nexus.cli export <run_id> --format html --out brief.html
```

The in-app **Access page** (`#/access`) serves copyable configs bound to your
actual origin.

---

## Accounts, privacy & incognito

- **Modes** (`NEXUS_AUTH_MODE`): `users` (default — accounts + sessions),
  `shared` (one bearer key), `off` (local dev). In `users` mode a configured
  API key still works as an admin token for scripts/MCP/CLI.
- **Sessions** are opaque, hashed-at-rest, revocable server-side cookies
  (+ CSRF double-submit). Passwords: PBKDF2-HMAC-SHA256, 600k iterations.
  Login is rate-limited; runs are owner-scoped everywhere (incl. SSE/exports).
- **Incognito runs** (eye-off toggle): never listed in history/board/projects,
  bypass the shared search cache, auto-purged 15 minutes after completion,
  on boot and on shutdown. For sensitive questions that must leave no trace
  in the history — the run itself is fully functional while it lives.
- **Persistence:** one SQLite file (`backend/.nexus/`) — delete it to wipe
  everything. Provider keys live only in env vars.
- **Tor:** onion tier reports readiness honestly (`/api/network/tor-status`,
  Settings → Tor network). Fetching `.onion` requires your proxy
  (`NEXUS_TOR_PROXY=socks5://127.0.0.1:9050`).

---

## Exports

Report tab downloads: **Markdown · HTML (styled, standalone) · TXT · JSON ·
CSV · BibTeX · ZIP (all formats + sources.json) · Bundle (re-importable) ·
PDF (print)**. Bundles re-import via History → *Import bundle*.

---

## API reference

| Route | Purpose |
|---|---|
| `GET /api/health` | Liveness, version, provider availability, counts |
| `GET /api/config` | Public config (depths, tiers, engines, auth mode) |
| `GET /api/providers` · `POST /api/providers/{name}/test` | Provider status · live probe |
| `GET /api/network/tor-status` | Tor readiness |
| `POST /api/runs` · `POST /api/runs/batch` | Create one / many runs (queued past cap) |
| `GET /api/runs` · `GET /api/runs/{id}` | Lists (project/status filters) · full envelope |
| `GET /api/runs/{id}/events` | SSE stream (`Last-Event-ID` resume) |
| `POST /api/runs/{id}/cancel` · `…/followup` · `…/share` | Cancel · linked follow-up · share link |
| `GET /api/runs/{id}/export?format=` | md/json/csv/bibtex/html/txt/zip/bundle |
| `POST /api/runs/import` | Re-import a bundle |
| `GET/POST /api/projects` · `POST /api/runs/{id}/project` | Project labels |
| `POST /api/auth/register\|login\|logout` · `GET /api/auth/me` | Accounts |
| `GET /api/shared/{token}` | Public shared brief |

Legacy aliases (`/research`, `/latest`, `/status`, `/ws`) are preserved.

---

## Configuration

See [`backend/.env.example`](backend/.env.example) — every knob is annotated.
Highlights:

| Variable | Default | Purpose |
|---|---|---|
| `NEXUS_AUTH_MODE` | `users` | `users` \| `shared` \| `off` |
| `NEXUS_PROVIDERS` | — | JSON provider array (`kind`, `api_key_env`, per-agent models) |
| `NEXUS_LOCAL_MODEL_SCAN` | `true` | Auto-discover local LLM runtimes at boot |
| `NEXUS_AGENT_STYLE` / `NEXUS_SWARM_AGENTS` | `swarm` / `auto` | Server-side agent defaults (per-run override in UI) |
| `NEXUS_ENGINES` | 12 keyless engines | Enabled search engines |
| `NEXUS_TOR_PROXY` | — | `socks5://127.0.0.1:9050` enables `.onion` fetching |
| `NEXUS_MAX_CONCURRENT_RUNS` | `4` | Parallel run slots (rest queue) |
| `NEXUS_DEFAULT_DEPTH` | `standard` | quick/standard/deep/exhaustive |

---

## Security model

- **SSRF guard:** private/loopback/link-local destinations refused, including
  after redirects; scheme allow-list; streaming byte caps.
- **Politeness:** robots.txt honoured (incl. crawl-delay), per-host pacing and
  concurrency caps — everywhere, onion included.
- **Hard guardrails:** no paywall/login bypass, no credential handling in v5,
  illegal-content blocklist for onion discovery, no deanonymisation of
  private individuals. Research targets *public* information.
- **Hardening:** bearer/session auth, login rate-limit, CSRF, body caps,
  request IDs, `nosniff`, CORS allow-list. `/api/health` stays open for probes.

---

## Testing

```bash
cd backend && ../.venv/bin/python -m pytest tests -q    # 68 tests
cd frontend && npm test                                  # 30 tests
```

Backend: API contracts (auth isolation, queue/batch, bundles, shares,
incognito lifecycle), provider adapters (recorded shapes), engine parsers,
MCP/CLI against stub clients, swarm ReAct loop, unit primitives.
Frontend: store stream lifecycle, event derivations, formatting, rendering.
CI never needs a live key — `scripts/probe_providers.py` + `docs/PROVIDER-TEST-RESULTS.md`
cover live acceptance when one is supplied.

---

## Project structure

```
backend/
  main.py            entrypoint · nexus/ package (see Architecture)
  scripts/probe_providers.py
  tests/             68 tests
  .env.example       annotated configuration
frontend/
  src/lib/           api · sse · store · derive · format · router
  src/components/    Sidebar · TopBar · Composer · SwarmPanel · …
  src/pages/         Landing · Run · Board · History · Settings · Access · Login · …
  src/styles/        liquid.css design system · vendored fonts
docs/                ARCHITECTURE-V3/V4/V5 · PLAN-V4/V5 · screenshots/v5/
Dockerfile · docker-compose.yml · Dockerfile.tor
```

---

<div align="center">

**NEXUS Research** — research that shows its work.

[Report an issue](https://github.com/crastatelvin/nexus-research/issues) · MIT License

</div>
