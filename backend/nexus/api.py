"""FastAPI application: REST, SSE with replay, WebSocket, exports, hardening.

Route layout
------------
/api/runs                 create + list
/api/runs/{id}            envelope
/api/runs/{id}/events     Server-Sent Events (Last-Event-ID aware)
/api/runs/{id}/cancel     cooperative cancellation
/api/runs/{id}/export     md | json | csv | bibtex
/api/config               safe runtime configuration
/api/health, /api/metrics ops endpoints
/ws                       legacy broadcast socket
/research, /latest, /status  v2-compatible aliases
"""
from __future__ import annotations

import asyncio
import json
import logging
import secrets
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.encoders import jsonable_encoder
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, Response, StreamingResponse

from .auth import (
    decrypt_secret,
    CSRF_COOKIE,
    CSRF_HEADER,
    SESSION_COOKIE,
    SESSION_TTL_SECONDS,
    encrypt_secret,
    hash_password,
    hash_token,
    new_csrf_token,
    new_session_token,
    resolve_secret_key,
    verify_password,
)
from .config import Settings
from .db import Store
from .demo import DemoEngine
from .events import EventBus
from .export import to_bibtex, to_bundle, to_csv, to_html, to_json, to_markdown, to_text, to_zip_bytes
from .llm import LLMRouter, discover_local_providers
from .models import AgentEvent, ResearchRequest, ResearchResult, RunOptions, StartResponse
from pydantic import BaseModel, Field
from .net import HttpClient, NetworkGuard
from .orchestrator import Orchestrator
from .providers import normalize_kind as _normalize_kind
from .search import SearchAggregator

logger = logging.getLogger("nexus.api")


class RegisterRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=8, max_length=256)
    display_name: str = Field(default="", max_length=80)


class BatchCreateRequest(BaseModel):
    questions: list[str] = Field(min_length=1, max_length=10)
    depth: str = "standard"
    mode: str = "auto"
    tiers: list[str] | None = None
    engines: list[str] | None = None
    project: str | None = None
    incognito: bool = False


class FollowupRequest(BaseModel):
    question: str = Field(min_length=3, max_length=600)


class ProjectRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class SetProjectRequest(BaseModel):
    project: str | None = Field(default=None, max_length=80)


class ImportBundleRequest(BaseModel):
    bundle: dict


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=8, max_length=256)


class UserProviderRequest(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    kind: str = "openai"
    base_url: str = Field(min_length=8, max_length=300)
    api_key: str = Field(default="", max_length=512)
    model: str = Field(min_length=1, max_length=160)
    models: dict[str, str] = Field(default_factory=dict)
    priority: int = 10


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=256)

TERMINAL_EVENTS = {"complete", "error", "cancelled"}


# --------------------------------------------------------------------------- #
# middleware
# --------------------------------------------------------------------------- #
class HardeningMiddleware:
    """Pure-ASGI: body cap, request id, security headers. No response buffering."""

    def __init__(self, app, *, max_body: int, request_id_header: str):
        self.app = app
        self.max_body = max_body
        self.header = request_id_header

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = {key.decode("latin-1").lower(): value.decode("latin-1")
                   for key, value in scope.get("headers", [])}
        try:
            length = int(headers.get("content-length") or 0)
        except ValueError:
            length = 0
        if length > self.max_body:
            await _plain(send, 413, "Request body too large.")
            return

        request_id = headers.get(self.header.lower()) or uuid4().hex[:16]

        async def send_wrapper(message):
            if message["type"] == "http.response.start":
                headers_list = list(message.get("headers", []))
                headers_list += [
                    (b"x-content-type-options", b"nosniff"),
                    (b"x-frame-options", b"SAMEORIGIN"),
                    (b"referrer-policy", b"strict-origin-when-cross-origin"),
                    (b"permissions-policy", b"camera=(), microphone=(), geolocation=()"),
                    (b"x-request-id", request_id.encode()),
                    (b"content-security-policy",
                     b"default-src 'self'; img-src 'self' data: https:; "
                     b"style-src 'self' 'unsafe-inline'; script-src 'self'; "
                     b"font-src 'self' data:; connect-src 'self' ws: wss: https:; "
                     b"frame-ancestors 'self'"),
                ]
                message = {**message, "headers": headers_list}
            await send(message)

        await self.app(scope, receive, send_wrapper)


async def _plain(send, status: int, text: str) -> None:
    body = text.encode()
    await send({"type": "http.response.start", "status": status,
                "headers": [(b"content-type", b"text/plain; charset=utf-8")]})
    await send({"type": "http.response.body", "body": body})


class RateLimiter:
    def __init__(self, per_minute: int):
        self.per_minute = max(1, per_minute)
        self._hits: dict[str, list[float]] = {}

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        window = [stamp for stamp in self._hits.get(key, []) if now - stamp < 60]
        if len(window) >= self.per_minute:
            self._hits[key] = window
            return False
        window.append(now)
        self._hits[key] = window
        return True

    def prune(self) -> None:
        now = time.monotonic()
        for key, stamps in list(self._hits.items()):
            live = [stamp for stamp in stamps if now - stamp < 60]
            if live:
                self._hits[key] = live
            else:
                self._hits.pop(key, None)


# --------------------------------------------------------------------------- #
# app factory
# --------------------------------------------------------------------------- #
def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()

    logging.basicConfig(
        level=getattr(logging, settings.log_level, logging.INFO),
        format="%(asctime)s %(levelname)-7s %(name)s :: %(message)s",
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        store = Store(settings)
        await store.init()
        purged_boot = await store.purge_incognito(older_than_minutes=0, terminal_only=False)
        if purged_boot:
            logger.info("purged %s incognito run(s) from previous session", purged_boot)
        recovered = await store.recover_interrupted()
        if recovered:
            logger.info("marked %s interrupted run(s) as errored", recovered)

        http = HttpClient(settings, store)
        await http.start()
        bus = EventBus(store)
        if settings.local_model_scan:
            discovered = await discover_local_providers(settings, http._client)  # type: ignore[arg-type]
            if discovered:
                settings.providers = sorted(
                    [*settings.providers, *discovered], key=lambda p: p.priority,
                )
                logger.info("discovered local provider(s): %s",
                            ", ".join(p.name for p in discovered))
        llm = LLMRouter(settings, http._client, bus, store)  # type: ignore[arg-type]
        await llm.probe()
        search = SearchAggregator(settings, http, store)
        demo = DemoEngine(settings.demo_event_delay_ms)
        orchestrator = Orchestrator(
            settings=settings, store=store, bus=bus, http=http,
            llm=llm, search=search, demo=demo,
        )

        app.state.settings = settings
        app.state.store = store
        app.state.bus = bus
        app.state.http = http
        app.state.llm = llm
        app.state.search = search
        app.state.orchestrator = orchestrator
        resumed = await orchestrator.resume_queued()
        if resumed:
            logger.info("resumed %s queued run(s)", resumed)
        app.state.limiter = RateLimiter(settings.rate_limit_per_minute)
        app.state.started_at = time.time()

        async def housekeeping():
            while True:
                await asyncio.sleep(300)
                try:
                    await store.cache_prune()
                    await store.purge_incognito()  # terminal incognito older than 15 min
                    app.state.limiter.prune()
                except Exception:  # noqa: BLE001
                    logger.exception("housekeeping failed")

        task = asyncio.create_task(housekeeping(), name="nexus-housekeeping")
        try:
            yield
        finally:
            task.cancel()
            await orchestrator.shutdown()
            await store.purge_incognito(older_than_minutes=0, terminal_only=False)
            await http.close()
            await store.close()

    app = FastAPI(
        title=f"{settings.app_name} API",
        version=settings.version,
        description="Multi-agent research pipeline with cited, verified evidence.",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID", "Content-Disposition"],
    )
    app.add_middleware(
        HardeningMiddleware, max_body=settings.max_body_bytes,
        request_id_header=settings.request_id_header,
    )

    # -- auth -------------------------------------------------------------- #
    # Modes: off (local dev, no auth) | shared (one bearer key) |
    # users (accounts + server-side sessions). In users mode a configured
    # NEXUS_API_KEY still works as an admin API token for scripts.
    login_attempts: dict[str, list[float]] = {}

    def _bearer_token(request: Request) -> str:
        token = request.headers.get("authorization", "")
        if token.lower().startswith("bearer "):
            token = token[7:]
        return token.strip()

    async def authenticate(request: Request) -> None:
        request.state.user = None
        mode = settings.auth_mode
        if mode == "off":
            return
        if mode == "shared":
            token = _bearer_token(request) or request.query_params.get("api_key", "")
            if not token or not secrets.compare_digest(token, settings.api_key):
                raise HTTPException(status_code=401, detail="Invalid or missing API key.")
            return
        bearer = _bearer_token(request)
        if bearer and settings.api_key and secrets.compare_digest(bearer, settings.api_key):
            request.state.user = {"id": "api-key", "email": "api-key", "role": "admin",
                                  "display_name": "API key"}
            return
        cookie_token = request.cookies.get(SESSION_COOKIE, "")
        token = bearer or cookie_token or request.query_params.get("api_key", "")
        user = None
        if token:
            user = await app.state.store.get_session_user(hash_token(token))
        if not user:
            raise HTTPException(status_code=401, detail="Login required.")
        request.state.user = user
        if cookie_token and not bearer and request.method not in ("GET", "HEAD", "OPTIONS"):
            header = request.headers.get(CSRF_HEADER, "")
            cookie = request.cookies.get(CSRF_COOKIE, "")
            if not header or not cookie or not secrets.compare_digest(header, cookie):
                raise HTTPException(status_code=403, detail="Missing CSRF token.")

    def _visible_user_id(request: Request) -> str | None:
        """None = see everything (off/shared/admin); else scope to this user."""
        if settings.auth_mode != "users":
            return None
        user = getattr(request.state, "user", None) or {}
        if user.get("role") == "admin":
            return None
        return user.get("id")

    def _check_run_access(request: Request, run) -> None:
        scope = _visible_user_id(request)
        if scope is not None and run.user_id != scope:
            raise HTTPException(status_code=404, detail="Run not found.")

    def _owner_id(request: Request) -> str:
        """BYOK bucket: account id in users mode, shared constants otherwise."""
        if settings.auth_mode == "users":
            user = getattr(request.state, "user", None) or {}
            return user.get("id") or "local"
        return "local"

    async def _llm_available_for(request: Request) -> bool:
        if app.state.llm.available:
            return True
        return await app.state.llm.user_provider_count(_owner_id(request)) > 0

    def _public_user_provider(row: dict) -> dict:
        enc = row.get("api_key_enc") or ""
        return {
            "id": row["id"], "name": row["name"], "kind": row.get("kind") or "openai",
            "base_url": row["base_url"], "model": row.get("model") or "",
            "models": {}, "priority": row.get("priority", 10),
            "has_key": bool(enc), "key_hint": "••••" + (row.get("api_key_hint") or ""),
            "created_at": row.get("created_at"),
        }

    def rate_limit(request: Request) -> None:
        client = request.client.host if request.client else "unknown"
        if not app.state.limiter.allow(client):
            raise HTTPException(status_code=429, detail="Rate limit exceeded.")

    dependencies = [Depends(rate_limit), Depends(authenticate)]

    # -- routers ----------------------------------------------------------- #
    api = APIRouter(prefix="/api", dependencies=dependencies)
    legacy = APIRouter(dependencies=dependencies)

    # -- account auth (exempt from `authenticate`; rate-limited only) ------- #
    auth_api = APIRouter(prefix="/api/auth", dependencies=[Depends(rate_limit)])

    def _public_user(user: dict) -> dict:
        return {"id": user["id"], "email": user["email"],
                "display_name": user.get("display_name", ""),
                "role": user.get("role", "user")}

    def _is_secure(request: Request) -> bool:
        return request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"

    async def _start_session(request: Request, user: dict) -> JSONResponse:
        token = new_session_token()
        token_hash = hash_token(token)
        ip = request.client.host if request.client else None
        await app.state.store.create_session(
            token_hash=token_hash, user_id=user["id"],
            expires_at=time.time() + SESSION_TTL_SECONDS,
            ip=ip, user_agent=request.headers.get("user-agent", ""),
        )
        response = JSONResponse({"user": _public_user(user), "auth_mode": settings.auth_mode,
                                 "registration_open": settings.allow_registration,
                                 # Bearer token for split-domain deployments (frontend on
                                 # Vercel/Pages, API elsewhere) where cookies can't cross.
                                 "token": token})
        secure = _is_secure(request)
        response.set_cookie(SESSION_COOKIE, token, max_age=SESSION_TTL_SECONDS,
                            path="/", httponly=True, samesite="lax", secure=secure)
        response.set_cookie(CSRF_COOKIE, new_csrf_token(), max_age=SESSION_TTL_SECONDS,
                            path="/", httponly=False, samesite="lax", secure=secure)
        return response

    def _check_login_rate(request: Request, email: str) -> None:
        key = f"{request.client.host if request.client else '?'}:{email.lower()}"
        now = time.time()
        attempts = [t for t in login_attempts.get(key, []) if now - t < 300]
        if len(attempts) >= 10:
            raise HTTPException(status_code=429, detail="Too many login attempts. Try again in a few minutes.")
        attempts.append(now)
        login_attempts[key] = attempts

    @auth_api.post("/register")
    async def register(payload: RegisterRequest, request: Request):
        if settings.auth_mode != "users":
            raise HTTPException(status_code=400, detail="User accounts are not enabled (set NEXUS_AUTH_MODE=users).")
        if not settings.allow_registration:
            raise HTTPException(status_code=403, detail="Registration is disabled on this server.")
        email = payload.email.strip().lower()
        if "@" not in email or "." not in email.rsplit("@", 1)[-1]:
            raise HTTPException(status_code=422, detail="Enter a valid email address.")
        _check_login_rate(request, email)
        role = "admin" if await app.state.store.count_users() == 0 else "user"
        user = await app.state.store.create_user(
            user_id=str(uuid4()), email=email,
            password_hash=hash_password(payload.password),
            display_name=payload.display_name.strip(), role=role,
        )
        if user is None:
            raise HTTPException(status_code=409, detail="An account with that email already exists.")
        return await _start_session(request, user)

    @auth_api.post("/login")
    async def login(payload: LoginRequest, request: Request):
        if settings.auth_mode != "users":
            raise HTTPException(status_code=400, detail="User accounts are not enabled (set NEXUS_AUTH_MODE=users).")
        if not settings.allow_registration:
            raise HTTPException(status_code=403, detail="Registration is disabled on this server.")
        email = payload.email.strip().lower()
        _check_login_rate(request, email)
        user = await app.state.store.get_user_by_email(email)
        # Verify against a dummy hash shape when missing to keep timing uniform-ish.
        stored = user["password_hash"] if user else "pbkdf2_sha256$600000$AAAAAAAAAAAAAAAAAAAAAA==$AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="
        if not verify_password(payload.password, stored):
            raise HTTPException(status_code=401, detail="Invalid email or password.")
        return await _start_session(request, user)

    @auth_api.post("/logout")
    async def logout(request: Request):
        token = request.cookies.get(SESSION_COOKIE, "") or _bearer_token(request)
        if token:
            await app.state.store.delete_session(hash_token(token))
        response = JSONResponse({"ok": True})
        response.delete_cookie(SESSION_COOKIE, path="/")
        response.delete_cookie(CSRF_COOKIE, path="/")
        return response

    @auth_api.post("/change-password")
    async def change_password(payload: ChangePasswordRequest, request: Request):
        if settings.auth_mode != "users":
            raise HTTPException(status_code=400, detail="User accounts are not enabled.")
        token = request.cookies.get(SESSION_COOKIE, "") or _bearer_token(request)
        user = await app.state.store.get_session_user(hash_token(token)) if token else None
        if not user:
            raise HTTPException(status_code=401, detail="Login required.")
        if not verify_password(payload.current_password, user["password_hash"]):
            raise HTTPException(status_code=401, detail="Current password is incorrect.")
        await app.state.store.update_password(user["id"], hash_password(payload.new_password))
        return {"ok": True}

    @auth_api.get("/me")
    async def me(request: Request):
        if settings.auth_mode != "users":
            return {"user": None, "auth_mode": settings.auth_mode,
                    "registration_open": settings.allow_registration}
        bearer = _bearer_token(request)
        if bearer and settings.api_key and secrets.compare_digest(bearer, settings.api_key):
            return {"user": {"id": "api-key", "email": "api-key", "role": "admin",
                             "display_name": "API key"}, "auth_mode": "users"}
        token = request.cookies.get(SESSION_COOKIE, "") or bearer
        user = await app.state.store.get_session_user(hash_token(token)) if token else None
        return {"user": _public_user(user) if user else None, "auth_mode": "users",
                "registration_open": settings.allow_registration}

    app.include_router(auth_api)

    shared_api = APIRouter(prefix="/api/shared", dependencies=[Depends(rate_limit)])

    @shared_api.get("/{token}")
    async def shared_run(token: str):
        run = await app.state.store.get_share_run(hash_token(token))
        if run is None or run.result is None:
            raise HTTPException(status_code=404, detail="Share link not found or expired.")
        return jsonable_encoder(run)

    app.include_router(shared_api)

    # health is intentionally outside auth so load balancers can probe it
    @app.get("/api/health", include_in_schema=True)
    async def health():
        counts = await app.state.store.counts()
        return {
            "status": "ok",
            "version": settings.version,
            "llm_configured": settings.llm_configured,
            "llm_available": app.state.llm.available,
            "engines": app.state.search.enabled_engines(),
            "runs": counts,
            "uptime_seconds": int(time.time() - app.state.started_at),
        }

    @api.get("/config")
    async def config():
        payload = settings.public()
        payload["llm_configured"] = settings.llm_configured
        payload["llm_available"] = app.state.llm.available
        payload["engines_runtime"] = app.state.search.enabled_engines()
        return payload

    @api.get("/metrics")
    async def metrics():
        counts = await app.state.store.counts()
        return {
            "runs": counts,
            "active_contexts": len(app.state.orchestrator.active),
            "queued_runs": app.state.orchestrator.pending_count,
            "http": dict(app.state.http.stats),
            "llm": app.state.llm.status(),
            "subscribers": {
                run_id: app.state.bus.subscriber_count(run_id)
                for run_id in list(app.state.orchestrator.active)
            },
            "uptime_seconds": int(time.time() - app.state.started_at),
        }

    @api.get("/providers")
    async def providers():
        return {"providers": app.state.llm.status()}

    @api.get("/network/tor-status")
    async def tor_status():
        """Is a Tor SOCKS proxy reachable? (onion tier readiness, honestly reported)"""
        import asyncio as _asyncio
        from urllib.parse import urlsplit as _urlsplit

        configured = bool(settings.tor_proxy)
        candidates: list[tuple[str, int]] = []
        reachable = False
        proxy_label = None
        if configured:
            parts = _urlsplit(settings.tor_proxy)
            host = parts.hostname or "127.0.0.1"
            port = parts.port or 9050
            candidates.append((host, port))
            proxy_label = f"{host}:{port}"
        else:
            candidates = [("127.0.0.1", 9050), ("127.0.0.1", 9150)]

        checks = []
        for host, port in candidates:
            ok = False
            try:
                reader, writer = await _asyncio.wait_for(
                    _asyncio.open_connection(host, port), timeout=1.5,
                )
                ok = True
                writer.close()
                try:
                    await writer.wait_closed()
                except Exception:
                    pass
            except Exception:  # noqa: BLE001 - closed/refused/timeout all mean "not there"
                ok = False
            checks.append({"host": host, "port": port, "reachable": ok})
            reachable = reachable or ok

        return {
            "configured": configured,
            "proxy": proxy_label,
            "reachable": reachable,
            "onion_ready": reachable,
            "checked": checks,
        }

    @api.get("/user-providers")
    async def list_user_providers(request: Request):
        rows = await app.state.store.list_user_providers(_owner_id(request))
        secret = resolve_secret_key(settings)
        out = []
        for row in rows:
            item = _public_user_provider(row)
            try:
                plain = decrypt_secret(row["api_key_enc"], secret) if row.get("api_key_enc") else ""
            except Exception:  # noqa: BLE001
                plain = ""
            item["key_hint"] = ("••••" + plain[-4:]) if len(plain) >= 4 else ("••••" if plain else "no key")
            try:
                item["models"] = json.loads(row.get("models_json") or "{}")
            except ValueError:
                item["models"] = {}
            out.append(item)
        return {"providers": out}

    @api.post("/user-providers", status_code=201)
    async def create_user_provider(payload: UserProviderRequest, request: Request):
        from urllib.parse import urlsplit as _urlsplit
        base = payload.base_url.strip().rstrip("/")
        parts = _urlsplit(base)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise HTTPException(status_code=422, detail="base_url must be an http(s) URL.")
        host = (parts.hostname or "").lower()
        guard = NetworkGuard(settings.allow_private_networks)
        if not host.endswith(".onion") and not await guard.is_public(host):
            raise HTTPException(
                status_code=400,
                detail="base_url host is not public. (Loopback/private endpoints are "
                       "only allowed when the server allows private networks.)",
            )
        owner = _owner_id(request)
        secret = resolve_secret_key(settings)
        encrypted = encrypt_secret(payload.api_key.strip(), secret) if payload.api_key.strip() else ""
        row = await app.state.store.create_user_provider(
            provider_id=str(uuid4()), user_id=owner, name=payload.name.strip(),
            kind=_normalize_kind(payload.kind), base_url=base, api_key_enc=encrypted,
            model=payload.model.strip(), models=payload.models or {},
            priority=int(payload.priority or 10),
        )
        app.state.llm.invalidate_user(owner)
        item = _public_user_provider(row)
        item["key_hint"] = "••••" + payload.api_key.strip()[-4:] if len(payload.api_key.strip()) >= 4 else "••••"
        item["models"] = payload.models or {}
        return item

    @api.delete("/user-providers/{provider_id}")
    async def delete_user_provider(provider_id: str, request: Request):
        owner = _owner_id(request)
        deleted = await app.state.store.delete_user_provider(provider_id, owner)
        if not deleted:
            raise HTTPException(status_code=404, detail="Provider not found.")
        app.state.llm.invalidate_user(owner)
        return {"deleted": True}

    @api.post("/user-providers/{provider_id}/test")
    async def test_user_provider(provider_id: str, request: Request):
        from .config import ProviderConfig as _PC
        from .llm import LLMRouter as _Router
        from .llm import ProviderState as _PS
        owner = _owner_id(request)
        row = await app.state.store.get_user_provider(provider_id, owner)
        if row is None:
            raise HTTPException(status_code=404, detail="Provider not found.")
        secret = resolve_secret_key(settings)
        try:
            key = decrypt_secret(row["api_key_enc"], secret) if row.get("api_key_enc") else ""
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=400, detail=f"Stored key undecryptable: {exc}") from exc
        try:
            models = json.loads(row.get("models_json") or "{}")
        except ValueError:
            models = {}
        cfg = _PC(name=row["name"], base_url=row["base_url"], api_key=key,
                  kind=row.get("kind") or "openai", model=row.get("model") or "",
                  models={str(k): str(v) for k, v in (models or {}).items()}, timeout=120.0)
        router = _Router(settings, app.state.http._client, None, app.state.store)  # type: ignore[arg-type]
        import asyncio as _asyncio
        router._states = [_PS(config=cfg, client=app.state.http._client,  # type: ignore[arg-type]
                              semaphore=_asyncio.Semaphore(1))]
        result = await router.test_provider(row["name"])
        result["provider_id"] = provider_id
        return result

    @api.post("/providers/{name}/test")
    async def test_provider(name: str):
        result = await app.state.llm.test_provider(name)
        if result.get("error") and "unknown provider" in result["error"]:
            raise HTTPException(status_code=404, detail=result["error"])
        return result

    @api.post("/runs/batch", response_model=list[StartResponse], status_code=202)
    async def create_batch(payload: BatchCreateRequest, request: Request):
        if settings.auth_mode == "users" and not getattr(request.state, "user", None):
            raise HTTPException(status_code=401, detail="Login required.")
        created = []
        for raw_question in payload.questions:
            question = " ".join(raw_question.split()).strip()
            if len(question) < 3:
                continue
            req = ResearchRequest(question=question, depth=payload.depth,  # type: ignore[arg-type]
                                  mode=payload.mode, tiers=payload.tiers, engines=payload.engines,
                                  incognito=payload.incognito)
            options = req.resolved_options()
            mode = _resolve_mode(options, await _llm_available_for(request))
            run_id = str(uuid4())
            await app.state.store.create_run(
                run_id=run_id, question=question, options=options, mode=mode,
                user_id=_visible_user_id(request), project=payload.project,
                incognito=bool(payload.incognito or options.incognito),
            )
            started = app.state.orchestrator.spawn(run_id, question, options, mode, user_id=_owner_id(request))
            created.append(StartResponse(run_id=run_id, status=started))
        if not created:
            raise HTTPException(status_code=422, detail="No valid questions supplied.")
        return created

    @api.post("/runs/import", response_model=StartResponse, status_code=201)
    async def import_bundle(payload: ImportBundleRequest, request: Request):
        bundle = payload.bundle or {}
        if str(bundle.get("format", "")).startswith("nexus-bundle") is False:
            raise HTTPException(status_code=422, detail="Not a NEXUS bundle (missing format marker).")
        try:
            result = ResearchResult.model_validate(bundle.get("result") or {})
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=422, detail=f"Bundle result invalid: {exc}") from exc
        question = str(bundle.get("question") or result.question or "Imported run")[:600]
        try:
            options = RunOptions.model_validate(bundle.get("options") or {})
        except Exception:
            options = RunOptions()
        run_id = str(uuid4())
        await app.state.store.create_run(
            run_id=run_id, question=question, options=options,
            mode=str(bundle.get("mode") or result.mode or "demo"),
            user_id=_visible_user_id(request),
        )
        await app.state.store.set_result(run_id, result)
        return StartResponse(run_id=run_id, status="complete")

    @api.post("/runs", response_model=StartResponse, status_code=202)
    async def create_run(payload: ResearchRequest, request: Request):
        options = payload.resolved_options()
        mode = _resolve_mode(options, app.state.llm.available)

        run_id = str(uuid4())
        owner = _visible_user_id(request)
        await app.state.store.create_run(
            run_id=run_id, question=payload.question, options=options, mode=mode,
            user_id=owner, incognito=bool(options.incognito),
        )
        started = app.state.orchestrator.spawn(run_id, payload.question, options, mode, user_id=_owner_id(request))
        return StartResponse(run_id=run_id, status=started)

    @api.get("/runs")
    async def list_runs(request: Request, limit: int = Query(default=30, ge=1, le=100),
                        status: str | None = None, project: str | None = None):
        runs = await app.state.store.list_runs(
            limit=limit, status=status, user_id=_visible_user_id(request), project=project,
        )
        return jsonable_encoder(runs)

    @api.get("/runs/{run_id}")
    async def get_run(run_id: str, request: Request):
        run = await app.state.store.get_run(run_id)
        if run is None:
            raise HTTPException(status_code=404, detail="Run not found.")
        _check_run_access(request, run)
        return jsonable_encoder(run)

    @api.delete("/runs/{run_id}")
    async def delete_run(run_id: str, request: Request):
        existing = await app.state.store.get_run(run_id)
        if existing is None:
            raise HTTPException(status_code=404, detail="Run not found.")
        _check_run_access(request, existing)
        orchestrator = app.state.orchestrator
        orchestrator.cancel(run_id)
        deleted = await app.state.store.delete_run(run_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Run not found.")
        return {"deleted": True, "run_id": run_id}

    @api.post("/runs/{run_id}/cancel")
    async def cancel_run(run_id: str, request: Request):
        run = await app.state.store.get_run(run_id)
        if run is None:
            raise HTTPException(status_code=404, detail="Run not found.")
        _check_run_access(request, run)
        if run.status in {"complete", "error", "cancelled"}:
            return {"cancelled": False, "status": run.status}
        if app.state.orchestrator.dequeue(run_id):
            await app.state.store.set_error(run_id, "Cancelled by operator.", cancelled=True)
            await app.state.bus.publish(
                run_id, type="cancelled", agent="NEXUS", status="cancelled",
                message="Run cancelled while queued.", data={},
            )
            return {"cancelled": True, "status": "cancelled"}
        cancelled = app.state.orchestrator.cancel(run_id)
        await app.state.store.request_cancel(run_id)
        return {"cancelled": cancelled, "status": "cancelling"}

    @api.post("/runs/{run_id}/followup", response_model=StartResponse, status_code=202)
    async def followup(run_id: str, payload: FollowupRequest, request: Request):
        parent = await app.state.store.get_run(run_id)
        if parent is None:
            raise HTTPException(status_code=404, detail="Run not found.")
        _check_run_access(request, parent)
        options = parent.options.model_copy(deep=True)
        options.mode = parent.mode  # type: ignore[assignment]
        mode = (_resolve_mode(options, await _llm_available_for(request)) if parent.mode == "auto" else parent.mode)
        new_id = str(uuid4())
        await app.state.store.create_run(
            run_id=new_id, question=payload.question.strip(), options=options, mode=mode,
            user_id=_visible_user_id(request), project=parent.project,
            parent_run_id=run_id, incognito=bool(parent.incognito),
        )
        started = app.state.orchestrator.spawn(new_id, payload.question.strip(), options, mode, user_id=_owner_id(request))
        return StartResponse(run_id=new_id, status=started)

    @api.get("/projects")
    async def list_projects(request: Request):
        names = await app.state.store.list_projects(user_id=_visible_user_id(request))
        return {"projects": names}

    @api.post("/projects")
    async def create_project(payload: ProjectRequest):
        # Projects are implicit (a label on runs); creating one is stateless.
        return {"name": payload.name.strip()}

    @api.post("/runs/{run_id}/project")
    async def set_project(run_id: str, payload: SetProjectRequest, request: Request):
        run = await app.state.store.get_run(run_id)
        if run is None:
            raise HTTPException(status_code=404, detail="Run not found.")
        _check_run_access(request, run)
        project = payload.project.strip() if payload.project else None
        await app.state.store.set_run_project(run_id, project or None)
        return {"run_id": run_id, "project": project or None}

    @api.get("/runs/{run_id}/events.json")
    async def events_json(run_id: str, request: Request, after: int = 0, limit: int = Query(default=500, le=2000)):
        run = await app.state.store.get_run(run_id)
        if run is not None:
            _check_run_access(request, run)
        events = await app.state.bus.replay(run_id, after_seq=after, limit=limit)
        return jsonable_encoder(events)

    @api.get("/runs/{run_id}/events")
    async def stream_events(run_id: str, request: Request,
                            last_event_id: str | None = None,
                            after: int = 0):
        run = await app.state.store.get_run(run_id)
        if run is None:
            raise HTTPException(status_code=404, detail="Run not found.")
        _check_run_access(request, run)

        try:
            cursor = int(last_event_id) if last_event_id not in (None, "") else after
        except ValueError:
            cursor = 0

        bus = app.state.bus
        store = app.state.store

        async def stream():
            queue = await bus.subscribe(run_id)
            terminal = False
            try:
                backlog = await bus.replay(run_id, after_seq=cursor, limit=1000)
                highest = cursor
                yield "retry: 3000\n\n"
                for event in backlog:
                    highest = max(highest, event.seq)
                    yield _sse(event)
                    if event.type in TERMINAL_EVENTS:
                        terminal = True
                if terminal:
                    return

                while True:
                    if await request.is_disconnected():
                        break
                    try:
                        event = await asyncio.wait_for(queue.get(), timeout=15.0)
                    except asyncio.TimeoutError:
                        state = await store.get_run(run_id)
                        if state and state.status in {"complete", "error", "cancelled"}:
                            break
                        yield ": keepalive\n\n"
                        continue
                    if event.seq <= highest:
                        continue
                    highest = event.seq
                    yield _sse(event)
                    if event.type in TERMINAL_EVENTS:
                        break
            finally:
                await bus.unsubscribe(run_id, queue)

        return StreamingResponse(
            stream(), media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache, no-transform",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    @api.post("/runs/{run_id}/share")
    async def create_share(run_id: str, request: Request):
        run = await app.state.store.get_run(run_id)
        if run is None or run.result is None:
            raise HTTPException(status_code=404, detail="Completed run not found.")
        _check_run_access(request, run)
        token = new_session_token()
        expires = time.time() + 7 * 24 * 3600  # 7-day default
        owner = (getattr(request.state, "user", None) or {}).get("id")
        await app.state.store.create_share(
            token_hash=hash_token(token), run_id=run_id,
            created_by=owner, expires_at=expires,
        )
        return {"token": token, "url": f"#/shared/{token}",
                "expires_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(expires))}

    @api.delete("/shared/{token}")
    async def revoke_share(token: str, request: Request):
        # Owner-scoped revoke: verify the token belongs to a visible run.
        run = await app.state.store.get_share_run(hash_token(token))
        if run is None:
            raise HTTPException(status_code=404, detail="Share link not found.")
        _check_run_access(request, run)
        await app.state.store.delete_share(hash_token(token))
        return {"revoked": True}

    @api.get("/runs/{run_id}/export")
    async def export_run(run_id: str, request: Request, format: str = Query(default="md")):
        run = await app.state.store.get_run(run_id)
        if run is not None:
            _check_run_access(request, run)
        if run is None or run.result is None:
            raise HTTPException(status_code=404, detail="Completed run not found.")

        fmt = format.lower()
        base = f"nexus-{run_id[:8]}"
        if fmt in {"md", "markdown"}:
            return _download(to_markdown(run.result), f"{base}.md", "text/markdown; charset=utf-8")
        if fmt == "json":
            return _download(to_json(run.result), f"{base}.json", "application/json")
        if fmt == "csv":
            return _download(to_csv(run.result), f"{base}.csv", "text/csv; charset=utf-8")
        if fmt == "html":
            return _download(to_html(run.result), f"{base}.html", "text/html; charset=utf-8")
        if fmt == "txt":
            return _download(to_text(run.result), f"{base}.txt", "text/plain; charset=utf-8")
        if fmt == "zip":
            return _download(to_zip_bytes(run.result), f"{base}.zip", "application/zip")
        if fmt == "bundle":
            body = to_bundle(run.result, question=run.question,
                             options=run.options.model_dump(), mode=run.mode)
            return _download(body, f"{base}-bundle.json", "application/json")
        if fmt in {"bib", "bibtex"}:
            return _download(to_bibtex(run.result), f"{base}.bib", "application/x-bibtex")
        raise HTTPException(status_code=400, detail="Unsupported format. Use md, json, csv, bib, html, txt, zip or bundle.")

    # -- legacy aliases ---------------------------------------------------- #
    @legacy.post("/research", response_model=StartResponse, status_code=202)
    async def legacy_create(payload: ResearchRequest, request: Request):
        return await create_run(payload, request)

    @legacy.get("/research/{run_id}")
    async def legacy_get(run_id: str, request: Request):
        return await get_run(run_id, request)

    @legacy.get("/latest")
    async def legacy_latest(request: Request):
        scope = _visible_user_id(request)
        if scope is None:
            run = await app.state.store.get_latest()
        else:
            runs = await app.state.store.list_runs(limit=1, status="complete", user_id=scope)
            run = await app.state.store.get_run(runs[0].run_id) if runs else None
        if run is None:
            raise HTTPException(status_code=404, detail="No completed run found.")
        return jsonable_encoder(run)

    @legacy.get("/runs")
    async def legacy_runs(request: Request, limit: int = Query(default=30, ge=1, le=100)):
        return await list_runs(request=request, limit=limit)

    @legacy.get("/status")
    async def legacy_status():
        counts = await app.state.store.counts()
        return {
            "active_runs": counts["active"],
            "completed_runs": counts["complete"],
            "total_runs": counts["total"],
            "groq_configured": settings.llm_configured,
            "llm_configured": settings.llm_configured,
        }

    app.include_router(api)
    app.include_router(legacy)

    # -- websocket --------------------------------------------------------- #
    @app.websocket("/ws")
    async def websocket_endpoint(websocket: WebSocket, run_id: str | None = None):
        await websocket.accept()
        topic = run_id or "*"
        bus = app.state.bus
        queue = await bus.subscribe(topic)
        try:
            await websocket.send_json({"type": "hello", "topic": topic,
                                       "seq": 0, "message": "NEXUS stream ready."})
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=20.0)
                except asyncio.TimeoutError:
                    await websocket.send_json({"type": "keepalive"})
                    continue
                await websocket.send_json(jsonable_encoder(event))
        except WebSocketDisconnect:
            pass
        except Exception:  # noqa: BLE001
            pass
        finally:
            await bus.unsubscribe(topic, queue)

    # -- SPA --------------------------------------------------------------- #
    dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    index_html = dist / "index.html"
    if index_html.exists():
        @app.get("/{path_name:path}", include_in_schema=False)
        async def spa(path_name: str = ""):
            target = (dist / path_name).resolve()
            try:
                target.relative_to(dist.resolve())
            except ValueError:
                raise HTTPException(status_code=404)
            if target.is_file():
                return Response(content=target.read_bytes(),
                                media_type=_media_type(target.suffix))
            return HTMLResponse(index_html.read_text())

    return app


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def _resolve_mode(options: RunOptions, llm_available: bool) -> str:
    if options.mode == "auto":
        return "live" if llm_available else "demo"
    if options.mode == "live" and not llm_available:
        raise HTTPException(
            status_code=400,
            detail="Live mode requires a reachable LLM provider. Set NEXUS_PROVIDERS "
                   "or GROQ_API_KEY, or use demo mode.",
        )
    return options.mode


def _sse(event: AgentEvent) -> str:
    payload = json.dumps(jsonable_encoder(event), ensure_ascii=False)
    return f"id: {event.seq}\ndata: {payload}\n\n"


def _download(content: str, filename: str, media_type: str) -> Response:
    return Response(
        content=content, media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _media_type(suffix: str) -> str:
    return {
        ".html": "text/html", ".js": "text/javascript", ".css": "text/css",
        ".json": "application/json", ".svg": "image/svg+xml", ".png": "image/png",
        ".jpg": "image/jpeg", ".webp": "image/webp", ".woff2": "font/woff2",
        ".ico": "image/x-icon",
    }.get(suffix.lower(), "application/octet-stream")
