# NEXUS v4 — Detailed Implementation Plan & Tracking Checklist

> Companion to [`PLAN-V4.md`](PLAN-V4.md) (strategy) — this file is the
> **execution tracker**. Every item gets checked off only when implemented
> *and* verified (tests green / live smoke). Commits land per phase on
> branch `v3-liquid` and are pushed after each phase.

**Decisions locked (plan §10):** auth default `off` for local dev ·
stdlib PBKDF2 password hashing (no new dep) · stay on SQLite · Tor is
operator-run (detect + status, no bundled binary) · JS-render tier deferred ·
bespoke orchestration core stays (no AutoGen/CrewAI/LangGraph).

**Design bar for every phase:** working code (no stubs), tests, premium
Liquid Glass UI, fluid motion (spring easings, staggered reveals, skeleton
states), responsive + reduced-motion respected, no console errors.

---

## Phase 0 — Baseline ✅
- [x] v3 committed & pushed (`9284327`)
- [x] Strategy plan committed (`74781bb`, `docs/PLAN-V4.md`)

## Phase 1 — Providers: all kinds + testing harness
Backend:
- [x] `ProviderConfig.kind` (`openai|anthropic|gemini|cohere|azure`) + `api_key_env` support, backwards-compatible with v3 config
- [x] Env presets: `ANTHROPIC_API_KEY`, `GOOGLE_API_KEY`/`GEMINI_API_KEY`, `COHERE_API_KEY`, `AZURE_OPENAI_API_KEY` (+ `*_MODEL` overrides) auto-register when no `NEXUS_PROVIDERS`
- [x] Adapter payload builders + response parsers + usage parsers per kind in `llm.py`
- [x] Per-kind auth headers (Bearer / `x-api-key`+version / `x-goog-api-key` / `api-key`)
- [x] `LLMRouter.list_models(name)` per kind (best-effort discovery)
- [x] `LLMRouter.test_provider(name)` → reachability, model list, tiny JSON smoke, latency, token usage, masked errors
- [x] `probe()` extended: local *and* remote providers marked healthy/unhealthy at startup
- [x] `GET /api/providers` (no secrets, masked) + `POST /api/providers/{name}/test`
- [x] `scripts/probe_providers.py` CLI (exit code reflects failures)
- [x] Unit tests: MockTransport fixtures per adapter (request shape + response parse + usage), failover still intact

Frontend:
- [x] Settings page (`#/settings`, glass): provider cards (kind badge, model, health dot, calls/tokens), **Test** button with spinner + result toast/inline report, model list
- [x] TopBar gear nav entry; route registered

Verify:
- [x] Backend tests green; frontend tests green; build clean
- [ ] Live smoke: probe CLI against configured (unreachable) provider reports failure cleanly; demo run unaffected

## Phase 1.5 — Swarm-style ReAct agents (added by operator request)
- [x] `backend/nexus/swarm.py`: ReAct workers (search/fetch/retrieve/finish tools), shared blackboard, supervisor handoffs, isolated worker failures
- [x] Integrated into SCOUT: spine always runs; swarm augments live runs when LLM available; demo mode emits identical event shapes
- [x] Config: `NEXUS_AGENT_STYLE=swarm|pipeline`, `NEXUS_SWARM_AGENTS=auto|n`, `NEXUS_SWARM_MAX_STEPS`
- [x] Frontend: `deriveSwarm` + premium `SwarmPanel` (live worker cards, thoughts, actions, handoffs) in run sidebar
- [x] Tests: backend ReAct loop with scripted fake LLM/search/fetch; frontend deriveSwarm units

## Phase 2 — Auth: login / logout / users
Backend:
- [x] `auth.py`: PBKDF2 hashing (600k iters, salted), session token issue/verify (hashed at rest)
- [x] DB: `users`, `sessions` tables; `runs.user_id` migration (nullable = legacy)
- [x] `NEXUS_AUTH_MODE=off|shared|users` (derived: key set → `shared`, else `off`)
- [x] Endpoints: `POST /api/auth/register`, `POST /api/auth/login`, `POST /api/auth/logout`, `GET /api/auth/me`
- [x] Cookie session (`HttpOnly` + CSRF double-submit for mutations), Bearer session token also accepted for API clients
- [x] Login rate-limit (per-IP attempts window) + generic errors
- [x] Ownership scoping: get/list/cancel/delete/export/SSE filtered by owner (admin sees all); `off` mode = unchanged behaviour
- [x] Tests: register/login/logout cycle, cookie rejection after logout, cross-user 404 isolation, `off` mode regression

Frontend:
- [x] Login/Register page (glass, animated), route guard in `off`/`users` modes
- [x] TopBar: user chip + avatar menu (logout), or "Log in" button
- [x] `api.js`: `credentials:'include'`, CSRF header injection; store: `user`, `login/logout/loadMe` actions
- [x] Tests: store auth actions with fake client; App renders login when users-mode + anonymous

Verify: full cycle via API test + browser smoke (register → run → logout → login → history intact).

## Phase 3 — Parallel runs, board, persistence v2
Backend:
- [x] DB-backed queue: `spawn()` respects cap, excess stays `queued`; `_pump()` on completion; boot resumes queued runs (`recover_interrupted` keeps its semantics for `running`)
- [x] `POST /api/runs/batch` (1–10 questions, shared options)
- [x] `POST /api/runs/{id}/cancel` also cancels queued; add `cancel-all` for owner
- [x] Projects: `projects` table + `runs.project` column; `POST/GET /api/projects`; `?project=` filter on list
- [x] Lineage: `runs.parent_run_id`; follow-up endpoint `POST /api/runs/{id}/followup {question}`
- [x] Bundle: `GET /api/runs/{id}/export?format=bundle` (JSON) + `POST /api/runs/import` (re-create completed run from bundle)
- [x] Tests: queue cap + pump order, batch create, project filter, bundle round-trip, follow-up lineage

Frontend:
- [x] Runs board (`#/board`): live polling cards (stage mini-rail, progress, cancel), batch composer (multi-line questions → batch), click-through to workspace
- [x] Multi-run awareness: board completion toasts; TopBar "active runs" count chip
- [x] History: project filter chips + assign-project select; New project inline form
- [x] Compare view (`#/compare/:a/:b`): two completed runs side-by-side (confidence, coverage, summary, findings, sources)
- [x] Follow-up: "Ask follow-up" on completed run → linked new run
- [x] Bundle: Download bundle button (Report tab) + Import on History (file picker, JSON)

Verify: batch launched from board UI (2 runs complete); bundle round-trip + follow-up lineage tested; recovered a real pre-v4 DB migration-ordering bug (index before column) — fixed + regression test added; frontend tier picker now actually reaches RunOptions (latent bug fixed).

## Phase 4 — Deep web, dark web, citation upgrades
Backend:
- [x] New engines: `openalex`, `crossref`, `semanticscholar`, `europepmc` (deep-web DB connectors), `mojeek`, `gitlab`, `stackexchange`; optional `bing` (key-gated like Brave/Tavily)
- [x] Engine registry defaults documented; tier weights updated
- [x] `GET /api/network/tor-status` (configured? reachable? candidate ports 9050/9150 probe)
- [x] Onion UX honesty: ahmia engine reports `unavailable` reason when disabled; bounded `.onion` link discovery stays fetch-time-only (depth-1 via existing redirect handling — no crawler)
- [x] Source provenance: `accessed_at`, `snapshot_url` (web.archive.org), on `Source` model for live + demo paths
- [x] Claim quote locators: `char_start/char_end` into source snapshot text in `rag.py`
- [x] Tests: engine payload parsers (MockTransport), tor-status shaping, snapshot URL building, quote locator correctness

Frontend:
- [x] Sources cards: "Accessed <date>" + Archive link; tier chip for onion shows Tor state
- [x] TopBar/Settings: Tor status indicator on Settings page (Network section)
- [x] Landing engine strip reflects new engines automatically via `/api/config`

Verify: config lists new engines; demo + mocked-engine tests; tor-status endpoint responds correctly with/without Tor.

## Phase 5 — Premium polish & ops extras
- [x] Share links: `POST /api/runs/{id}/share` → token; public `GET /api/shared/{token}`; `#/shared/:token` read-only page; revoke endpoint
- [x] Cost surface: Settings provider cards show tokens/calls (from Phase 1 status) + per-run metrics already present
- [x] Docker: `Dockerfile` (frontend build → python runtime) + `docker-compose.yml` (app + optional `tor`/`searxng` profiles), `.dockerignore`
- [x] README + ARCHITECTURE-V3 updated to v4 reality (`docs/ARCHITECTURE-V4.md` delta); `docs/PROVIDER-TEST-RESULTS.md` template ready for live-key checklist. Note: Docker files written but image build **not exercised** (no Docker daemon in dev env).
- [x] Final full verification: both suites, build, live demo run, browser smoke (desktop+mobile, dark+light), bundle size report

## Live-key acceptance (after operator supplies key) — §9 of PLAN-V4
- [ ] `scripts/probe_providers.py` green for the real provider
- [ ] Settings → Test button agrees
- [ ] Live `standard` run: real sources, quote-verified claims, resolving citations
- [ ] Failover drill (bad primary key → secondary/demo fallback labelled)

## Deferred / explicitly out of scope for v4
- JS-rendered (headless browser) fetch tier — documented seam only
- OAuth (Google/GitHub) — schema-ready, build when requested
- Postgres/Redis scale-out — SQLite queue design keeps the door open
- True stage-resume after crash — retry-with-lineage instead
- Framework migration (LangGraph et al.) — see ADR note in PLAN-V4 §1
- Authenticated/cookie-vault fetching — credential handling needs its own threat review


---

## Final status (v4.0.0)
- Phases 0–5 implemented and committed phase-by-phase on `v3-liquid`.
- Backend: 53 tests · Frontend: 29 tests · production build clean (~85 KB JS gzip).
- Browser-verified: landing, run workspace + swarm panel, board batch launch,
  history projects/import, provider Settings + test button, Tor card, login
  register→logout cycle (users mode), shared public brief, mobile layouts.
- **Pending operator action:** supply a real provider key → run the
  live-key acceptance checklist above with `docs/PROVIDER-TEST-RESULTS.md`.
- **Deferred (unchanged):** JS-render fetch tier, OAuth, Postgres scale-out,
  true stage-resume, framework migration, cookie-vault fetching, native PDF
  (print-to-PDF covers it), scheduled runs/webhooks.
