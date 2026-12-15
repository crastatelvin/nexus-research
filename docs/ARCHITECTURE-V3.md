# NEXUS v3 — Architecture

v3 is a ground-up rebuild of the v1/v2 monolith (`backend/main.py` + a handful
of React pages) into a small, dependency-light package with three hard goals:

1. **Verifiable research** — every claim in the brief carries a quote, and every
   quote is checked character-by-character against the page it cites.
2. **Ultra-lightweight & fast** — one SQLite file, one HTTP client pool, no
   broker, no queue, no heavy SDKs. Boot in ~1s, frontend ≈ 78 KB gzipped.
3. **Multi-source by default** — five retrieval tiers (surface, academic, code,
   community, onion) searched concurrently and fused, even in demo mode.

---

## 1. Pipeline

```
question
  │
  ▼
SCOUT ── plan (LLM or heuristic) ── fan-out search ── fetch & extract ── dedupe
  │                                                                      │
  ▼                                                                      ▼
ANALYST ── chunk ── hybrid index (BM25 + embeddings) ── retrieve ── extract findings
  │
  ▼
VERIFIER ── quote grounding (supported / partial / unsupported) ── coverage, domain diversity
  │
  ▼
CRITIC ── adversarial review ── confidence calibrated against measured grounding
  │
  ▼
SCRIBE ── cited brief (fallbacks keep it honest when evidence is thin)
```

Stages never silently no-op: a failed LLM call degrades to a deterministic
fallback (heuristic queries, template brief) and records a warning on the run,
so the UI can show *why* a brief looks thin instead of pretending otherwise.

### Depth profiles

Defined in `backend/nexus/config.py` (`DEPTH_PROFILES`):

| Depth | Queries | Sources | Findings | Token budget | Deadline |
|---|---|---|---|---|---|
| quick | 2 | 4 | 6 | 9k | 90s |
| standard | 4 | 8 | 11 | 28k | 180s |
| deep | 6 | 14 | 18 | 64k | 360s |
| exhaustive | 9 | 22 | 26 | 130k | 600s |

Every run enforces its token budget and deadline; timeout with findings
produces a *partial* brief labelled as such, timeout without findings errors.

## 2. Backend (`backend/nexus/`)

| Module | Responsibility |
|---|---|
| `config.py` | Env-driven `Settings`, provider parsing, depth profiles. No import-time I/O. |
| `models.py` | Pydantic contracts for requests, runs, findings, verification, report, metrics. |
| `db.py` | Async SQLite store (`backend/.nexus/nexus.sqlite`): runs, events, HTTP/search caches. WAL mode, no ORM. |
| `events.py` | In-process event bus: sequenced events, replay tail, subscriber queues. |
| `llm.py` | OpenAI-compatible client over raw `httpx` (no vendor SDKs). Priority failover, circuit breaker, retries, JSON repair, per-run token ledger, local-provider health probe. |
| `net.py` | The only module that touches the network. Pooled HTTP/2 client, per-host token bucket + concurrency cap, robots.txt cache (longest-match, crawl-delay), SSRF guard (private/loopback/link-local blocked, redirect re-checked), streaming byte caps, ETag/304-aware cache, optional Tor SOCKS client for `.onion`. |
| `search.py` | Engine adapters + aggregator: URL canonicalisation, reciprocal-rank fusion, tier weights, domain-quality priors, per-domain diversity selection. |
| `crawl.py` | Article extraction (BeautifulSoup, decomposed-node safe), readability-ish scoring, chunking, simhash near-duplicate detection, BM25. |
| `rag.py` | Hybrid index (BM25 + hashed embeddings), quote verification, coverage/agreement metrics, citation sanitisation. |
| `agents.py` | The five stage agents + `ResearchContext`. Demo branches live here too. |
| `orchestrator.py` | Run lifecycle: spawn/cancel/timeout, stage timing + token accounting, result assembly, partial-result finalisation. |
| `demo.py` | Deterministic synthetic corpus (8 documents, 8 distinct fake domains) so demo runs exercise the *real* verifier, exports and UI. Seeded by question hash. |
| `export.py` | Markdown / JSON / CSV / BibTeX renderers. |
| `api.py` | FastAPI app factory: REST + SSE + legacy WebSocket, auth/rate-limit/hardening middleware, SPA fallback serving `frontend/dist`. |

Entrypoint: `backend/main.py` → `create_app()`.

### Search tiers & engines

| Tier | Engines | Notes |
|---|---|---|
| surface | duckduckgo, wikipedia, searxng*, brave*, tavily* | `*` only register with credentials/URL configured |
| academic | arxiv | Atom API |
| code | github | Anonymous-friendly (60 req/h unauthenticated, token raises it) |
| community | hackernews | Algolia API on news.ycombinator.com |
| onion | ahmia | Clearnet index of onion services; fetching `.onion` pages requires `NEXUS_TOR_PROXY` |

Default engine set needs **no API keys**: `duckduckgo,wikipedia,arxiv,hackernews,github`.

### Network policy (non-negotiables)

- Private/loopback/link-local/reserved addresses are refused, including after
  redirects (`NEXUS_ALLOW_PRIVATE_NETWORKS` exists for local development only).
- robots.txt is honoured by default, including `Crawl-delay`.
- Every body is size-capped **while streaming**; the connection is not trusted.
- `.onion` hosts are refused unless a Tor proxy client is configured — the
  tier fails closed, never silently falling back to clearnet.

### LLM providers

`NEXUS_PROVIDERS` (JSON array) or legacy single-provider env vars
(`GROQ_API_KEY`, `NEXUS_LLM_*`, optional Ollama). Providers are OpenAI-compatible
and tried in priority order with a circuit breaker. Per-agent model overrides
(`models: {scout, analyst, critic, scribe}`) are supported. At startup a local
provider is probed; if unreachable it is marked unhealthy so `mode=auto`
degrades to demo instead of burning retries mid-run.

### Modes

- `auto` — live when a provider is healthy, demo otherwise (resolved server-side at run creation).
- `live` — requires a provider; rejected up front if none is available.
- `demo` — deterministic synthetic evidence through the real pipeline. Clearly
  badged in the UI and in every export.

## 3. Frontend (`frontend/src/`)

React 19 + Vite, **zero runtime dependencies beyond React**, no CSS framework,
no icon library, no router package.

- `styles/liquid.css` — the Liquid Glass design system: CSS-variable tokens for
  dark/light themes, specular rims, sheen sweeps, ambient blobs, responsive
  breakpoints (1280 / 980 / 660), reduced-motion and print rules.
- `styles/fonts.css` + vendored variable fonts (Inter, Newsreader, JetBrains
  Mono, latin subsets, ~145 KB) — no CDN, no layout shift.
- `lib/api.js` — fetch client, API-key storage, export downloads.
- `lib/sse.js` — `fetch` streaming SSE parser with `Last-Event-ID` resume.
- `lib/store.js` — single external store (`useSyncExternalStore`). One stream
  loop: connect → replay from last seq → apply → jittered reconnect → poll
  fallback after 6 failures → stop on terminal event. Selectors must return
  stable references; derived state goes through the memoized `useDerived`.
- `lib/derive.js` — pure event-log derivations (stage states, progress) — trivially testable.
- `lib/router.js` — hash router (`#/`, `#/run/:id`, `#/history`), deep-linkable from any static host.
- `components/` — TopBar, Composer, StageRail, Tabs, Overview, Evidence,
  Sources, ReportView, MetricsView, VerificationCard, Activity, CommandPalette
  (⌘K), Ambient, ui primitives, RichText (paragraphs, **bold**, `code`, clickable `[S#]` citations).
- `pages/` — LandingPage, RunPage (workspace), HistoryPage.

Citation flow is bidirectional: clicking `[S1]` in prose opens Sources focused
on that card; "Focus evidence" on a source opens Evidence filtered to its
findings; switching tabs clears the filter so it never strands the user.

## 4. Transport & API

Base path `/api`. Runs are created with `POST /api/runs` (202) and streamed via
`GET /api/runs/{id}/events` (SSE: `retry:` + `id:` framing, backlog replay
first, terminal event ends the stream). The frontend's SSE client resumes from
the last seen `seq`; `Last-Event-ID` is honoured server-side.

| Route | Purpose |
|---|---|
| `GET /api/health` | Liveness + counts + provider availability (outside auth, for probes) |
| `GET /api/config` | Public settings: depths, tiers, engines, runtime flags |
| `GET /api/metrics` | Run counts, HTTP stats, LLM provider status, subscribers |
| `POST /api/runs` | Create run → `{run_id, status}` |
| `GET /api/runs?limit&status` | Run summaries (history) |
| `GET /api/runs/{id}` | Full run envelope incl. `result` |
| `DELETE /api/runs/{id}` | Cancel + delete |
| `POST /api/runs/{id}/cancel` | Cooperative cancellation |
| `GET /api/runs/{id}/events` | SSE stream |
| `GET /api/runs/{id}/events.json?after=` | Event replay (poll fallback / refresh recovery) |
| `GET /api/runs/{id}/export?format=md\|json\|csv\|bibtex` | Downloads (PDF = browser print of the Report tab) |

Legacy aliases kept for compatibility: `POST /research`, `GET /research/{id}`,
`GET /latest`, `GET /runs`, `GET /status`, and `/ws` WebSocket replay.

Optional hardening, all env-gated: bearer auth (`NEXUS_API_KEY`), per-IP rate
limit, body-size cap, request-id + nosniff headers, CORS allow-list.

## 5. Data model (run envelope)

```
{ run_id, question, options{depth, mode, tiers, ...}, status, mode,
  progress, stage, created_at, completed_at, error, result }
result = { sources[], findings[] (claims[] w/ verdict+support), synthesis,
           verification, critique, report (citations[] as objects),
           metrics, warnings }
```

`verification` is computed deterministically, never by an LLM: coverage =
supported + ½·partial over all claims; agreement = share of findings cited by
≥2 distinct domains.

## 6. Performance notes

- Backend: single process, async throughout, connection pooling with keep-alive,
  SQLite WAL with a response cache (ETag revalidation, 6h fetch TTL, 15m search
  TTL) — repeat runs are mostly cache hits.
- Frontend: 252 KB JS (77 KB gzip) + 40 KB CSS (9 KB gzip) + 145 KB fonts,
  all self-hosted. Hash routing means the SPA works served by FastAPI itself.
- Demo runs complete in well under a second; live time is bounded by the depth
  deadline, not by the slowest engine (engines fan out concurrently).

## 7. Tests

- Backend: `backend/tests/` — API contract tests + unit tests (URL
  canonicalisation, extraction, robots, citations, demo determinism, LLM JSON
  repair). 23 tests.
- Frontend: `src/lib/*.test.js` + `src/App.test.jsx` (jsdom) — derive/format
  units, store stream lifecycle with a fake client, landing/palette/run-route
  renders. 26 tests.
