# NEXUS v4 — delta over ARCHITECTURE-V3.md

Read [`ARCHITECTURE-V3.md`](ARCHITECTURE-V3.md) first; this file records only
what v4 adds.

## New modules
| Module | Role |
|---|---|
| `backend/nexus/providers.py` | Wire-format adapters (OpenAI-compat, Anthropic, Gemini, Cohere, Azure): payloads, response/usage parsing, model discovery URLs. Pure functions, fixture-tested. |
| `backend/nexus/swarm.py` | ReAct researcher swarm: parallel workers (one per sub-question) with search/fetch/retrieve/finish tools over a shared blackboard; supervisor handoffs; deterministic demo trace. Augments — never replaces — the deterministic SCOUT spine + VERIFIER. |
| `backend/nexus/auth.py` | PBKDF2 password hashing, opaque session tokens (hashed at rest), CSRF double-submit constants. Stdlib only. |

## Behaviour changes
- **Providers:** `kind` + `api_key_env` in config; native env presets
  (`ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, `COHERE_API_KEY`, Azure trio)
  auto-register. `GET /api/providers`, `POST /api/providers/{name}/test`,
  `list_models()` discovery, probe covers remote providers at startup.
- **Auth:** `NEXUS_AUTH_MODE=off|shared|users` (derived from `NEXUS_API_KEY`
  when unset). Users mode: register/login/logout/me, server-side revocable
  sessions, per-user run ownership on every run endpoint (SSE included),
  first user = admin. `off` preserves exact v3 local behaviour.
- **Queue:** runs beyond `NEXUS_MAX_CONCURRENT_RUNS` wait FIFO in `queued`
  (no more 429); boot resumes queued runs, fails only interrupted `running`
  ones. `POST /api/runs/batch`, cancel-while-queued, follow-ups with
  `parent_run_id` lineage.
- **Persistence:** `runs.user_id/project/parent_run_id` (migration-safe on
  pre-v4 DBs), `users/sessions/shares` tables, project labels + filters,
  bundle export (`format=bundle`) / import round-trip, public expiring
  share links (`/api/shared/{token}`, `#/shared/:token`).
- **Engines:** +OpenAlex, Crossref, Semantic Scholar, Europe PMC, Mojeek,
  GitLab, Stack Exchange (keyless defaults → 12 runtime engines), Bing
  (key-gated). `GET /api/network/tor-status` reports Tor readiness honestly.
- **Provenance:** every source carries `accessed_at`, Wayback
  `snapshot_url`, content hash; every claim carries `char_start/char_end`
  into its source snapshot.
- **Deployment:** `Dockerfile` (frontend build → python runtime),
  `docker-compose.yml` with optional `tor`/`searxng` profiles (build not
  exercised in dev env — no Docker daemon there).

## Frontend additions
Settings page (provider test console + Tor card), Login page + route guard +
TopBar user chip/logout, Runs board (batch launcher, live polling), Compare
view, History projects/import/compare-select, SwarmPanel (live ReAct workers),
follow-up form + Share button on completed runs, SharedPage.
Bundle: JS ≈ 85 KB gz, CSS ≈ 10 KB gz, fonts 145 KB self-hosted.
