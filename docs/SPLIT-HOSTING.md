# Split hosting — no VPS required

The classic split: **static frontend on a free static host** +
**backend container on a cheap/free container platform**. NEXUS is already
shaped for this: one Dockerfile, one SQLite file, hash-routed SPA,
same-origin-or-Bearer auth.

```
┌─────────────────────────────┐      ┌──────────────────────────────┐
│  Vercel / Cloudflare Pages  │      │  Fly.io  (or HF Spaces /     │
│  static frontend (free)     │─────▶│  Render / Koyeb)             │
│  VITE_API_BASE=<api url>    │ API  │  FastAPI + SQLite volume     │
└─────────────────────────────┘      │  Docker: ./Dockerfile        │
                                     └──────────────────────────────┘
Browser ──Bearer session token──▶ API (no cookies needed cross-domain)
```

## Why not put everything on Vercel/Workers?
Serverless functions cap request duration (60s–5min) and have no persistent
filesystem — NEXUS runs are 1–5 minute jobs with SSE streaming and a SQLite
ledger. Containers are the right shape; static hosting is perfect for the SPA.

## Option A — Fly.io backend (recommended, pennies/month)
1. Create account + token: fly.io → Tokens → *Create Fly API Token*.
2. `flyctl auth login` locally **or** just give me the token.
3. `fly apps create nexus-research` (name must be globally unique — adjust in `fly.toml`)
4. `fly volumes create nexus_data --region sin --size 1`
5. `fly deploy` (uses `fly.toml` + `Dockerfile` at repo root)
6. Optional server key: `fly secrets set NEXUS_PROVIDERS='[...]'` —
   **not required**: with BYOK every visitor brings their own key.
7. Frontend: set `VITE_API_BASE=https://nexus-research.fly.dev` at build.

Config lives in [`fly.toml`](../fly.toml): 1 shared CPU / 512MB, auto-stop
when idle (SSE keeps it awake during runs), volume at `/data`.

## Option B — HuggingFace Spaces (free CPU, sleeps when idle)
1. Create a Space of type **Docker** under your account.
2. Push this repo's `Dockerfile` context to the Space git remote
   (`https://huggingface.co/spaces/<you>/<name>`).
3. Set Space secrets if you want a global provider (`NEXUS_PROVIDERS`).
Caveats: free CPU tier sleeps on inactivity (first hit is slow), SQLite
lives on the ephemeral layer unless you attach storage — fine for demos,
less so for BYOK multi-user persistence. Fly is the better default.

## Option C — Cloudflare Pages (frontend) + anything above (backend)
Identical to Option A for the frontend: `wrangler pages deploy frontend/dist`
after building with `VITE_API_BASE` set. Pages is free and unlimited-bandwidth;
pick Pages **or** Vercel, not both.

## Frontend-only deploy (Vercel)
Root directory = `frontend/`, config in [`frontend/vercel.json`](../frontend/vercel.json).
Environment variable: `VITE_API_BASE=https://<your-api-host>`.

## Auth across domains (already implemented)
Login/register responses include a `token` (the session token). The SPA
stores it and sends `Authorization: Bearer …` on API + SSE requests, so
split-domain works with zero cookies. Same-origin deploys still prefer the
HttpOnly cookie when no token is stored. CSRF applies only to cookie auth.

## Cost/limits cheat-sheet
| Piece | Platform | Cost | Notes |
|---|---|---|---|
| Frontend | Vercel / Cloudflare Pages | Free | Static dist, hash routing |
| Backend | Fly.io shared-cpu-1x 512MB | ~$2–5/mo at low volume, scale-to-stop | Volume keeps SQLite + BYOK keys |
| Backend alt | HF Spaces Docker free | $0 | Sleeps; ephemeral disk |
| Backend alt | Oracle Cloud Always Free ARM VM | $0 (card for signup) | That's a free VPS with SSH — needs a domain/DNS + reverse proxy |
| DNS/TLS | Fly provides `*.fly.dev` TLS free | $0 | Custom domain optional via Cloudflare DNS |

## What I need from you to actually deploy
Exactly **one** of:
- Fly.io API token (Option A), or
- HuggingFace token with Space-create rights (Option B), or
- SSH to any always-on box (Option C-style VPS, incl. Oracle free).

Plus (optional): a custom domain pointed at the backend (CNAME), otherwise
you get the platform subdomain. No global provider key is required —
users bring their own (BYOK), and your local Bynara key stays local-only.
