# Provider live-test results

Fill in when a real API key is supplied (PLAN-V4 §9). Keys themselves are
never recorded here — only provider kind, model, latency and pass/fail.

| Date | Provider (kind) | Model | Probe CLI | Settings → Test | Live standard run | Failover drill | Notes |
|---|---|---|---|---|---|---|---|
| _pending_ | _awaiting real key_ | | | | | | Run `backend/scripts/probe_providers.py` first |

## Checklist per provider
- [ ] `../.venv/bin/python scripts/probe_providers.py` exits 0 for this provider
- [ ] Settings page → Test provider shows healthy + model list
- [ ] Live `standard` run completes with quote-verified claims (coverage > 0)
- [ ] Citations resolve (source URL + Wayback snapshot)
- [ ] Failover: break primary key → run completes via secondary or labelled demo fallback
