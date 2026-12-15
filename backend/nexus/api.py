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

from .config import Settings
from .db import Store
from .demo import DemoEngine
from .events import EventBus
from .export import to_bibtex, to_csv, to_json, to_markdown
from .llm import LLMRouter
from .models import AgentEvent, ResearchRequest, RunOptions, StartResponse
from .net import HttpClient
from .orchestrator import Orchestrator
from .search import SearchAggregator

logger = logging.getLogger("nexus.api")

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
        recovered = await store.recover_interrupted()
        if recovered:
            logger.info("marked %s interrupted run(s) as errored", recovered)

        http = HttpClient(settings, store)
        await http.start()
        bus = EventBus(store)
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
        app.state.limiter = RateLimiter(settings.rate_limit_per_minute)
        app.state.started_at = time.time()

        async def housekeeping():
            while True:
                await asyncio.sleep(300)
                try:
                    await store.cache_prune()
                    app.state.limiter.prune()
                except Exception:  # noqa: BLE001
                    logger.exception("housekeeping failed")

        task = asyncio.create_task(housekeeping(), name="nexus-housekeeping")
        try:
            yield
        finally:
            task.cancel()
            await orchestrator.shutdown()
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
    def require_auth(request: Request) -> None:
        if not settings.api_key:
            return
        token = request.headers.get("authorization", "")
        if token.lower().startswith("bearer "):
            token = token[7:]
        token = token.strip() or request.query_params.get("api_key", "")
        if not token or not secrets.compare_digest(token, settings.api_key):
            raise HTTPException(status_code=401, detail="Invalid or missing API key.")

    def rate_limit(request: Request) -> None:
        client = request.client.host if request.client else "unknown"
        if not app.state.limiter.allow(client):
            raise HTTPException(status_code=429, detail="Rate limit exceeded.")

    dependencies = [Depends(rate_limit), Depends(require_auth)]

    # -- routers ----------------------------------------------------------- #
    api = APIRouter(prefix="/api", dependencies=dependencies)
    legacy = APIRouter(dependencies=dependencies)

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

    @api.post("/providers/{name}/test")
    async def test_provider(name: str):
        result = await app.state.llm.test_provider(name)
        if result.get("error") and "unknown provider" in result["error"]:
            raise HTTPException(status_code=404, detail=result["error"])
        return result

    @api.post("/runs", response_model=StartResponse, status_code=202)
    async def create_run(payload: ResearchRequest):
        options = payload.resolved_options()
        mode = _resolve_mode(options, app.state.llm.available)
        if len(app.state.orchestrator.active) >= settings.max_concurrent_runs:
            raise HTTPException(status_code=429,
                                detail="Too many concurrent runs. Try again shortly.")

        run_id = str(uuid4())
        await app.state.store.create_run(
            run_id=run_id, question=payload.question, options=options, mode=mode,
        )
        app.state.orchestrator.spawn(run_id, payload.question, options, mode)
        return StartResponse(run_id=run_id, status="queued")

    @api.get("/runs")
    async def list_runs(limit: int = Query(default=30, ge=1, le=100),
                        status: str | None = None):
        runs = await app.state.store.list_runs(limit=limit, status=status)
        return jsonable_encoder(runs)

    @api.get("/runs/{run_id}")
    async def get_run(run_id: str):
        run = await app.state.store.get_run(run_id)
        if run is None:
            raise HTTPException(status_code=404, detail="Run not found.")
        return jsonable_encoder(run)

    @api.delete("/runs/{run_id}")
    async def delete_run(run_id: str):
        orchestrator = app.state.orchestrator
        orchestrator.cancel(run_id)
        deleted = await app.state.store.delete_run(run_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Run not found.")
        return {"deleted": True, "run_id": run_id}

    @api.post("/runs/{run_id}/cancel")
    async def cancel_run(run_id: str):
        run = await app.state.store.get_run(run_id)
        if run is None:
            raise HTTPException(status_code=404, detail="Run not found.")
        if run.status in {"complete", "error", "cancelled"}:
            return {"cancelled": False, "status": run.status}
        cancelled = app.state.orchestrator.cancel(run_id)
        await app.state.store.request_cancel(run_id)
        return {"cancelled": cancelled, "status": "cancelling"}

    @api.get("/runs/{run_id}/events.json")
    async def events_json(run_id: str, after: int = 0, limit: int = Query(default=500, le=2000)):
        events = await app.state.bus.replay(run_id, after_seq=after, limit=limit)
        return jsonable_encoder(events)

    @api.get("/runs/{run_id}/events")
    async def stream_events(run_id: str, request: Request,
                            last_event_id: str | None = None,
                            after: int = 0):
        run = await app.state.store.get_run(run_id)
        if run is None:
            raise HTTPException(status_code=404, detail="Run not found.")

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

    @api.get("/runs/{run_id}/export")
    async def export_run(run_id: str, format: str = Query(default="md")):
        run = await app.state.store.get_run(run_id)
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
        if fmt in {"bib", "bibtex"}:
            return _download(to_bibtex(run.result), f"{base}.bib", "application/x-bibtex")
        raise HTTPException(status_code=400, detail="Unsupported format. Use md, json, csv or bib.")

    # -- legacy aliases ---------------------------------------------------- #
    @legacy.post("/research", response_model=StartResponse, status_code=202)
    async def legacy_create(payload: ResearchRequest):
        return await create_run(payload)

    @legacy.get("/research/{run_id}")
    async def legacy_get(run_id: str):
        return await get_run(run_id)

    @legacy.get("/latest")
    async def legacy_latest():
        run = await app.state.store.get_latest()
        if run is None:
            raise HTTPException(status_code=404, detail="No completed run found.")
        return jsonable_encoder(run)

    @legacy.get("/runs")
    async def legacy_runs(limit: int = Query(default=30, ge=1, le=100)):
        return await list_runs(limit=limit)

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
