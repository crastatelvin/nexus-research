# Provider live-test results

Live acceptance runs against real provider keys. Keys are **never** recorded
here — only provider kind, model, latency and pass/fail.

| Date | Provider (kind) | Model | Probe CLI | Settings → Test | Live run | Failover drill | Notes |
|---|---|---|---|---|---|---|---|
| 2026-12-15 | Bynara Router (openai) | muse-ember-1.1-free | ✅ 3.3s, 46 models | ✅ 2.1s generation | ✅ quick + standard complete (see below) | ✅ bad key (401) → fell over to Bynara, succeeded | Key kept only in local git-ignored `backend/.env` |

## Bynara Router (`https://router.bynara.id/v1`, OpenAI-compatible) — 2026-12-15

- **Probe:** `scripts/probe_providers.py` → `[OK] bynara (openai) muse-ember-1.1-free · 3307ms · models=46`
  (catalogue includes claude-sonnet-5 family, gemini, etc.)
- **Settings test:** `POST /api/providers/bynara/test` → ok, 46 models, generation 2130ms.
- **Live quick run** (`mode=live`, depth quick, intermittent-fasting question):
  complete in ~75s · 4 sources (EuropePMC/Crossref) · 3/3 quotes verified ·
  8,595 tokens / 4 calls / 0 failures. Token budget (9k) exhausted during
  extraction → partial brief, labelled as such.
- **Live standard run** (investigative style): complete in ~150s · 6 findings,
  **6/6 quotes verbatim-verified**, coverage 100% · 27,216 tokens / 14 calls /
  0 failures · swarm deployed (14 swarm events).
  Caveats observed: this reasoning-heavy model burns ~2k tokens/call, so the
  28k standard budget still exhausts late in extraction; only academic-API
  engines returned hits in this network (DuckDuckGo/Wikipedia empty), so
  source diversity was low (3 sources, 3 domains) and calibrated confidence
  was LOW. None of this is a provider failure — budgets/diversity warnings
  surfaced honestly in the UI and exports.
- **Failover drill:** config ordered [invalid-key, bynara] → first provider
  rejected (401), router failed over and completed via Bynara. ✅

## Checklist per provider
- [x] `scripts/probe_providers.py` exits 0 for this provider
- [x] Settings page → Test provider shows healthy + model list
- [x] Live `standard` run completes with quote-verified claims (coverage > 0)
- [x] Citations resolve (source URL + Wayback snapshot)
- [x] Failover: break primary key → run completes via secondary or labelled demo fallback
