# NEXUS v4 Plan — Providers, Auth, Parallel Runs, Persistence, Deep/Dark Web

> Status: **planning only — no code yet.** Current v3 committed & pushed as
> `9284327` on branch `v3-liquid`. Implementation starts after approval, and
> live-provider testing after the operator supplies a real API key.

---

## 0. Audit of v3 (what actually exists today)

| Area | State | Evidence |
|---|---|---|
| Multi-agent framework | **Bespoke** — no AutoGen/CrewAI/LangGraph | `grep autogen\|crewai\|langgraph` → nothing. Custom `STAGES` list + `ResearchContext` in `orchestrator.py`/`agents.py`; agents are plain async classes. |
| LLM providers | **OpenAI-compatible only** | `llm.py`: single `_call_provider` → `POST {base}/chat/completions`, `Authorization: Bearer …`. Works for OpenAI, Groq, OpenRouter, Together, Fireworks, Mistral, DeepSeek, Ollama, LM Studio, vLLM, llama.cpp, and local proxies (e.g. `localhost:8081/v1`). Fails for Anthropic, Google Gemini (native), Cohere, Azure OpenAI. `json_mode` flag is parsed but barely used. |
| Provider testing | **Partial** | Startup probe only for *local* URLs (GET `/models`, marks breaker). No per-provider test endpoint, no model discovery, no UI. |
| Auth | **Shared bearer key only** | `NEXUS_API_KEY` → `Authorization: Bearer` or `?api_key=`. No users, no login/logout, no sessions, runs are global. |
| Parallel runs | **Backend yes (≤4), frontend no** | `orchestrator.spawn()` = one asyncio task per run; `POST /api/runs` returns 429 past `NEXUS_MAX_CONCURRENT_RUNS` (default 4). Frontend store holds a **single** `runId` — you can start run B only by leaving run A. No queue, no batch, no compare view. |
| Persistence | **SQLite, single file** | `backend/.nexus/nexus.sqlite`: `runs`, `events`, `cache` tables; WAL; `recover_interrupted()` on boot. No projects/tags, no per-user ownership, no schema migrations, no backup/import, no full-text source snapshots (only excerpts). |
| Deep web | **Partial** | Quality APIs exist (arXiv, GitHub, HN, Wikipedia). No DB connectors (OpenAlex/Crossref/Semantic Scholar), no archive.org/Common Crawl, no JS-rendered pages, no authenticated fetch. |
| Dark web | **Partial, fails closed** | Ahmia index engine (opt-in, clearnet gateway) + `.onion` fetch **only** if `NEXUS_TOR_PROXY` is set; onion results are tier-weighted down (0.8). No Tor detection/management, no onion link discovery, no per-host circuit isolation. |
| Citations | **Exists, link-only** | Sources carry canonical URL + content hash + excerpt; quotes verified verbatim at run time. No `accessed_at` per quote, no character offsets, no archived snapshot links. |
| Exports | MD / JSON / CSV / BibTeX / print-PDF | `export.py`. No bundle (zip), no import. |

---

## 1. Framework check: AutoGen / CrewAI / LangGraph or bespoke?

**Answer: bespoke, deliberately.** The stage agents implement one small
protocol (`Agent.run(ctx)`) driven by a static `STAGES` table with per-stage
token/deadline accounting, deterministic fallbacks, and a code-level verifier
in the loop. That is functionally a hand-rolled state machine — the same shape
LangGraph would give us, minus ~hundreds of MB of dependencies.

| Option | Fit | Verdict |
|---|---|---|
| **Keep bespoke (recommended)** | Already does budgets, deadlines, cancellation, streaming events, demo mode, deterministic verification. Zero new deps; behaviour fully testable (24+26 tests). | ✅ Keep. Stability > novelty. |
| LangGraph | Graph/checkpoint model maps well; checkpointing would help resume. But migration rewrites orchestrator + event model for no user-visible gain today. | ⏸ Revisit if we need human-in-the-loop pauses / branching stages. |
| AutoGen (Microsoft Agent Framework) | Strong for conversational multi-agent; our pipeline is feed-forward, not conversational. Heavy. | ❌ Wrong shape. |
| CrewAI | Role/task DSL, opinionated; would fight our verifier-first design and JSON-schema contracts. | ❌ Wrong shape. |

**Plan:** keep bespoke core; add an ADR (`docs/adr/0001-bespoke-orchestration.md`)
recording why, plus a thin `Agent` protocol freeze so a future LangGraph
adapter is a localised change. No framework migration in v4.

---

## 2. Phase 1 — All-kinds-of-providers + testing harness

### 2.1 Provider adapter layer (`backend/nexus/providers/`)

One interface, one adapter per *wire format* (not per vendor):

```python
class ProviderAdapter(Protocol):
    async def chat_json(...) -> str      # messages → text (JSON expected)
    async def list_models() -> list[str] # discovery, best-effort
    async def probe() -> ProbeResult     # reachability + auth + latency
```

| Adapter | Covers | Wire quirks handled |
|---|---|---|
| `openai_compat` (exists, hardened) | OpenAI, Groq, OpenRouter, Together, Fireworks, Mistral, DeepSeek, xAI, Perplexity, Ollama, LM Studio, vLLM, llama.cpp, local proxies, **the operator's gemini-web2api** | `max_tokens` vs `max_completion_tokens`, reasoning-token fields, providers ignoring `response_format` (fall back to prompt+repair — already built), extra headers (OpenRouter `HTTP-Referer`/`X-Title`) |
| `anthropic` | Anthropic Messages API | `x-api-key` + `anthropic-version` headers, `/v1/messages`, system-as-field, `stop_reason`, native JSON via tool/prefill strategy |
| `gemini` | Google AI Studio / Vertex (native) | `x-goog-api-key`, `generateContent`, `generationConfig.responseMimeType=application/json`, safety settings off-for-JSON |
| `cohere` | Cohere v2 Chat | `/v2/chat`, message shapes |
| `azure_openai` | Azure deployments | deployment URL path + `api-version` query, `api-key` header |

Config schema v2 (backwards-compatible with today's `NEXUS_PROVIDERS`):

```json
{"name":"anthropic","kind":"anthropic","base_url":"https://api.anthropic.com",
 "api_key_env":"ANTHROPIC_API_KEY","model":"claude-sonnet-4-5",
 "models":{"scout":"claude-haiku-4-5"},"timeout":120,"priority":0}
```

- `api_key_env` preferred over inline `api_key` (secrets stay in env).
- Legacy env vars (`GROQ_API_KEY`, `NEXUS_LLM_*`, Ollama) keep working unchanged.
- Presets file: named profiles (`openai`, `groq`, `gemini-proxy`, `ollama-local`, …) so config is one line per provider.

### 2.2 Testing (before any real key is needed)

| Layer | What | How |
|---|---|---|
| Unit | Request/response translation per adapter | `httpx.MockTransport` fixtures shaped like real API payloads (recorded shapes, no live calls) |
| Contract | Router behaviour: failover order, breaker opens after 3 fails, budget stops mid-run, JSON repair path | Fake adapters in unit tests (pattern already used in `store.test.js` style on backend) |
| Probe endpoint | `POST /api/providers/{name}/test` → reachability, auth OK?, models list, tiny `generate_json` smoke (latency, tokens, JSON-valid?) | Admin/auth-gated; key **never** echoed (masked `sk-…last4`) |
| CLI | `scripts/probe_providers.py` — runs the same probe for every configured provider, exits non-zero on failure | Reused by CI-with-secrets later |
| Live acceptance | One `standard` deep run per provider kind once the operator's key lands | Checklist in §9 |

### 2.3 UI (Settings panel)

Providers list (name, kind, model, health, latency, calls/tokens), **Test**
button per provider, model discovery dropdown, per-agent model mapping,
enable/disable without restart (hot-reload config into `LLMRouter`).

**Acceptance:** every adapter passes its MockTransport suite; probe endpoint
works against a local stub server; legacy Groq/OLLAMA/proxy configs unchanged.

---

## 3. Phase 2 — Login / logout (full auth)

### 3.1 Model

- `users` table: `id, email, password_hash (argon2id — add `argon2-cffi`, or PBKDF2 stdlib to stay dependency-light; decide at build time), display_name, role (user|admin), created_at, disabled`.
- `sessions` table: `id, user_id, token_hash, created_at, expires_at, ip, ua` — server-side sessions ⇒ **logout really revokes**, unlike a bare JWT.
- Auth flow: `POST /api/auth/register`, `POST /api/auth/login` → `HttpOnly; SameSite=Lax; Secure(when https)` cookie + CSRF token header for mutations; `POST /api/auth/logout` (revoke + clear cookie); `GET /api/auth/me`.
- Guards: per-IP + per-account login rate limit with exponential backoff; constant-time verify; generic error messages (no user enumeration).
- Password reset: token-by-email when SMTP configured; **dev mode** prints a code/link to server log. (Email sending is out of scope unless operator wants it.)
- OAuth (Google/GitHub) as Phase 2b if wanted — needs client secrets; design the `identities` table now so it slots in.
- **Modes:** `NEXUS_AUTH_MODE=off|shared|users` — `off` = today's local behaviour (single implicit user), `shared` = current bearer key, `users` = full accounts. Default `off` for local dev, `users` recommended when exposed.

### 3.2 Ownership

- `runs.user_id` (nullable → legacy/global). History, SSE, exports, cancel/delete all scoped to owner; admins see all.
- Per-user settings (future): own provider keys, encrypted at rest with a server key (`NEXUS_SECRET_KEY`), never returned in plaintext.

### 3.3 UI

Login/logout pages (Liquid Glass), session chip + avatar menu in TopBar,
route guard (history/run pages redirect to login when `users` mode),
"logged out" clears stream + cache.

**Acceptance:** register→login→run→logout→old cookie rejected; user B cannot
fetch user A's run (404); `off` mode byte-identical behaviour to v3.

---

## 4. Phase 3 — Multiple researches together + persistence v2

### 4.1 Backend queue & batch

- Replace hard 429 with a **DB-backed queue**: run states `queued → running →
  complete|error|cancelled`; a scheduler claims up to `NEXUS_MAX_CONCURRENT_RUNS`
  (default 4) — survives restarts, gives priority + per-user fairness later.
- `POST /api/runs/batch {questions[], shared_options}` → creates N runs, returns ids.
- Cancel-all endpoint; existing per-run SSE unchanged (each run already has its own bus channel).
- *(Scale-out path, documented not built:* workers claim from SQLite; swap to
  Postgres/Redis only if multi-process is ever needed.*)*

### 4.2 Frontend multi-run

- Store: `runs: {}` map + `activeRunId`; stream manager with one SSE per
  *active* run (cap visible streams, poll the rest).
- **Runs board** (`#/board`): live cards for every queued/running run with
  stage rail + progress; click → workspace. Completion toast per run.
- **Compare view**: pick 2 runs → side-by-side claims/confidence/sources diff.

### 4.3 Persistence v2

- Schema migrations (numbered, idempotent) — `projects` (named collections of
  runs), `tags`, `run_notes`, `bookmarks` (saved sources), `parent_run_id`
  lineage (retry/follow-up runs link to origins).
- **Source snapshots:** store fetched full text + `accessed_at` + content hash
  (hash exists; promote snapshot store) so citations stay verifiable after
  pages change; quote locator = char offsets into snapshot.
- **Bundle export/import:** `.zip` (JSON + Markdown + sources.json) per run/project.
- `scripts/backup.sh` (sqlite `.backup` + timestamp), retention knob
  (`NEXUS_RETENTION_DAYS`, cache purge job already exists as housekeeping).
- Interrupted runs: boot recovery marks them `error(interrupted)` with a
  **Retry** action that spawns a linked child run (true stage-resume is a
  research project on its own — deferred, documented).

**Acceptance:** batch of 3 demo questions completes concurrently with board
progress; restart mid-run leaves a clean `interrupted` record + retry works;
project bundle round-trips through import.

---

## 5. Phase 4 — Deep web & dark web expansion (with citations everywhere)

Guardrails first (non-negotiable, already the v3 posture):
publicly reachable sources only · robots.txt honoured everywhere incl. onion ·
no credential stuffing / no bypassing paywalls or logins · **hard blocklist**:
no fetching CSAM or live illicit-market transaction flows; onion research is
for *discovering and citing public information*, framed as such in UI copy ·
no deanonymisation of private individuals · per-host rate caps everywhere.

### 5.1 More engines (each = one adapter class, same contract)

| Tier | Add | Notes |
|---|---|---|
| surface | Bing Web Search API, Google Programmable Search, Mojeek | Key-gated; register only when configured (pattern exists) |
| academic | OpenAlex, Crossref, Semantic Scholar, Europe PMC | Free APIs, structured metadata → better citations (DOI) |
| code | GitLab, Sourcegraph | Token-optional |
| community | Stack Exchange API, Lemmy (federated) | Reddit API is restricted — adapter only if operator supplies creds |
| archives | Internet Archive CDX, Common Crawl index | Snapshot links for citations; "as retrieved" provenance |

### 5.2 Deep web techniques

- **Database-first retrieval:** OpenAlex/Crossref/S2AG connectors query the
  *index* directly (the deep-web pattern: structured DBs behind forms).
- **JS-rendered pages (opt-in tier):** headless Chromium fetch behind
  `NEXUS_JS_FETCH=true` (Playwright sidecar; off by default — heavy). Same
  robots/SSRF/cap pipeline, just a different renderer.
- **Authenticated fetch (opt-in, later):** user-supplied cookies are a
  credential — store per-user, encrypted (§3.2), never logged, scoped per-domain,
  shown with a scary warning. Deferred unless explicitly wanted.

### 5.3 Dark web done properly

- **Tor management:** startup detection of common ports (9050/9150/custom),
  `GET /api/network/tor-status` (is it reachable? exit country?), clear UI
  state per tier chip ("Onion — no Tor" instead of silently empty results).
- **Onion search:** Ahmia (exists) + pluggable onion-index URLs; follow
  `.onion` links **bounded**: max depth 1, max hosts/run, robots per onion
  host, hard per-host timeout — discovery, not crawling the darknet.
- **Safety filters:** blocklist of known illegal-content patterns; results
  labelled with a content-warning badge; export stamps "dark-web sources:
  verify legality in your jurisdiction".
- Optional later: Tor control-port `NEWNYM` per onion host (circuit isolation) —
  admin-only, needs control auth; documented, not default.

### 5.4 Citations & links, upgraded

Every source gains: canonical URL · `accessed_at` · content hash ·
**archive snapshot URL** (`web.archive.org/web/<ts>/<url>`) · quote char-range
into the stored snapshot · DOI/arXiv id when the engine provides one.
BibTeX export already exists — richer metadata flows into it.

**Acceptance:** with Tor running, an onion-tier demo query returns Ahmia hits
with fetch attempts logged; without Tor the tier reports `unavailable`
honestly; every citation in a test run resolves to URL + snapshot + hash.

---

## 6. Feature backlog (everything else worth having, prioritised)

| # | Feature | Why | Phase |
|---|---|---|---|
| F1 | Provider Settings UI + test buttons | §2 | 1 |
| F2 | Login/logout + per-user runs | §3 | 2 |
| F3 | Runs board + batch create | §4 | 3 |
| F4 | Projects/tags/notes/bookmarks | persistence v2 | 3 |
| F5 | Bundle export/import (zip) | portability | 3 |
| F6 | More engines (OpenAlex, Crossref, S2, Bing, Mojeek, GitLab, SE…) | §5.1 | 4 |
| F7 | Tor status + bounded onion discovery | §5.3 | 4 |
| F8 | Archive snapshot citations | §5.4 | 4 |
| F9 | Follow-up chat on a completed run ("ask more about this brief") | new stage reuse; needs conversation store | 5 |
| F10 | Share links (public read-only, expiring) | collaboration | 5 |
| F11 | Scheduled/recurring runs + webhooks on completion | automation | 5 |
| F12 | Native PDF export (server-side) vs current print CSS | fidelity | 5 |
| F13 | Docker + compose (app + optional tor + searxng sidecars) | deployment | 5 |
| F14 | Cost dashboard per provider/user/agent | token ledger exists — surface it | 5 |
| F15 | Admin panel (users, quotas, audit log) | ops | 5 |

---

## 7. Phasing & estimates

| Phase | Scope | Size | Depends on |
|---|---|---|---|
| 0 | ✅ v3 committed & pushed (`9284327`) | done | — |
| 1 | Provider adapters (OpenAI-compat hardening, Anthropic, Gemini, Cohere, Azure), probe/test endpoint + CLI, Settings UI | M–L | — |
| 2 | Auth: users, sessions, login/logout UI, per-user runs | M | — |
| 3 | Queue + batch + runs board + compare; projects/tags/bundle persistence | L | 2 (ownership) recommended |
| 4 | Engine expansion, Tor status + bounded onion discovery, snapshot citations, optional JS tier | L | 1 (no), 3 (no) |
| 5 | Follow-up chat, share links, scheduling/webhooks, Docker, cost dashboard, admin | L | 2, 3 |

Each phase lands as its own commit(s) on `v3-liquid` (or a `v4-*` branch off
it) with tests — backend suite + frontend suite green before push.

## 8. Testing strategy (all phases)

- **Unit/contract:** MockTransport fixtures per provider adapter + recorded
  engine payloads; store/stream lifecycle tests for multi-run UI.
- **API:** auth matrix tests (anon/other-user/admin), queue claim semantics,
  batch creation, migration up/down on a temp DB.
- **E2E (Playwright, local):** login flow, batch of 2 demo runs on the board,
  citation click-through; screenshots for Liquid Glass regressions.
- **Live (gated):** `scripts/probe_providers.py` + one standard-depth run per
  provider kind — **only with operator-supplied keys**, never in CI.

## 9. Live-key acceptance checklist (when the key arrives)

1. `probe_providers.py` green for the configured provider (auth, models, JSON smoke).
2. `POST /api/providers/{name}/test` agrees with the CLI.
3. Live `standard` run: ≥1 tier returns real sources, every claim quote-verified
   against fetched text, report citations resolve.
4. Failover drill: kill primary (bad key) → run still completes via secondary or
   labelled demo fallback.
5. Record results in `docs/PROVIDER-TEST-RESULTS.md`.

## 10. Decisions needed from operator

1. **Auth default:** off-for-local (recommended) vs on-always?
2. **Password hashing:** argon2-cffi dep vs stdlib PBKDF2 (lighter)?
3. **DB future:** stay SQLite (recommended) or plan Postgres now?
4. **Tor:** operator-run Tor (recommended) vs bundled tor binary later?
5. **JS-rendered tier:** worth the Playwright weight in v4, or defer?
6. **Framework:** confirm bespoke core stays (§1 recommendation)?

---

*Next step: operator approval of this plan (+ answers to §10, any cuts/adds),
then Phase 1 coding. Real provider key testing slots into §9 the moment the
key is provided.*
