"""SQLite persistence — runs, events, and a small TTL cache.

Design notes
------------
* WAL mode, one short-lived connection per operation, executed in a worker
  thread so the event loop never blocks on disk.
* Events are append-only and sequenced per run, which is what makes replay
  (``Last-Event-ID``) exact rather than best-effort.
* The cache is shared by search, fetch, robots and embeddings. It is pruned
  opportunistically, never on the hot path.
"""
from __future__ import annotations

import asyncio
import json
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from .config import Settings
from .models import (
    AgentEvent,
    ResearchResult,
    RunEnvelope,
    RunOptions,
    RunStatus,
    RunSummary,
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    run_id           TEXT PRIMARY KEY,
    question         TEXT NOT NULL,
    options_json     TEXT NOT NULL,
    mode             TEXT NOT NULL,
    status           TEXT NOT NULL,
    progress         REAL NOT NULL DEFAULT 0,
    stage            TEXT,
    created_at       TEXT NOT NULL,
    updated_at       TEXT NOT NULL,
    started_at       TEXT,
    completed_at     TEXT,
    error            TEXT,
    result_json      TEXT,
    metrics_json     TEXT,
    tokens_total     INTEGER NOT NULL DEFAULT 0,
    source_count     INTEGER NOT NULL DEFAULT 0,
    confidence       TEXT,
    cancel_requested INTEGER NOT NULL DEFAULT 0,
    user_id          TEXT,
    project          TEXT,
    parent_run_id    TEXT,
    incognito        INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS users (
    id            TEXT PRIMARY KEY,
    email         TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    display_name  TEXT NOT NULL DEFAULT '',
    role          TEXT NOT NULL DEFAULT 'user',
    created_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id    TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    expires_at REAL NOT NULL,
    ip         TEXT,
    user_agent TEXT
);

CREATE TABLE IF NOT EXISTS events (
    run_id     TEXT NOT NULL,
    seq        INTEGER NOT NULL,
    ts         TEXT NOT NULL,
    type       TEXT NOT NULL,
    agent      TEXT NOT NULL,
    status     TEXT NOT NULL,
    message    TEXT NOT NULL,
    data_json  TEXT,
    PRIMARY KEY (run_id, seq)
);

CREATE TABLE IF NOT EXISTS cache (
    key        TEXT PRIMARY KEY,
    value      TEXT NOT NULL,
    expires_at REAL NOT NULL,
    created_at REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_runs_created ON runs(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_runs_status ON runs(status);
CREATE INDEX IF NOT EXISTS idx_events_run ON events(run_id, seq);
CREATE INDEX IF NOT EXISTS idx_cache_expiry ON cache(expires_at);
CREATE INDEX IF NOT EXISTS idx_runs_user ON runs(user_id);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);

CREATE TABLE IF NOT EXISTS user_providers (
    id          TEXT PRIMARY KEY,
    user_id     TEXT NOT NULL,
    name        TEXT NOT NULL,
    kind        TEXT NOT NULL DEFAULT 'openai',
    base_url    TEXT NOT NULL,
    api_key_enc TEXT NOT NULL DEFAULT '',
    model       TEXT NOT NULL DEFAULT '',
    models_json TEXT NOT NULL DEFAULT '{}',
    priority    INTEGER NOT NULL DEFAULT 10,
    enabled     INTEGER NOT NULL DEFAULT 1,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_user_providers_user ON user_providers(user_id);

CREATE TABLE IF NOT EXISTS shares (
    token_hash TEXT PRIMARY KEY,
    run_id     TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
    created_by TEXT,
    expires_at REAL NOT NULL,
    created_at TEXT NOT NULL
);
"""

TERMINAL = {"complete", "error", "cancelled"}


class Store:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.path = Path(settings.db_path)
        self._write_lock = asyncio.Lock()

    # -- plumbing ---------------------------------------------------------- #
    @contextmanager
    def _conn(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            conn.execute("PRAGMA busy_timeout=5000")
            yield conn
            conn.commit()
        finally:
            conn.close()

    async def init(self) -> None:
        def _init():
            with self._conn() as conn:
                # Migrate pre-v4 `runs` tables BEFORE the schema script runs:
                # its indexes reference the new columns.
                exists = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='runs'"
                ).fetchone()
                if exists:
                    cols = {row[1] for row in conn.execute("PRAGMA table_info(runs)")}
                    for name, decl in (("user_id", "TEXT"), ("project", "TEXT"), ("parent_run_id", "TEXT"),
                                       ("incognito", "INTEGER NOT NULL DEFAULT 0")):
                        if name not in cols:
                            conn.execute(f"ALTER TABLE runs ADD COLUMN {name} {decl}")
                conn.executescript(SCHEMA)
        await asyncio.to_thread(_init)

    async def close(self) -> None:
        return None

    # -- runs -------------------------------------------------------------- #
    async def create_run(self, *, run_id: str, question: str, options: RunOptions,
                         mode: str, user_id: str | None = None,
                         project: str | None = None,
                         parent_run_id: str | None = None,
                         incognito: bool = False) -> RunEnvelope:
        now = _now()
        options_json = options.model_dump_json()

        def _op():
            with self._conn() as conn:
                conn.execute(
                    "INSERT INTO runs (run_id, question, options_json, mode, status,"
                    " created_at, updated_at, user_id, project, parent_run_id, incognito)"
                    " VALUES (?, ?, ?, ?, 'queued', ?, ?, ?, ?, ?, ?)",
                    (run_id, question, options_json, mode, now, now,
                     user_id, project, parent_run_id, 1 if incognito else 0),
                )
        await asyncio.to_thread(_op)
        return RunEnvelope(
            run_id=run_id, question=question, options=options, mode=mode,  # type: ignore[arg-type]
            status="queued", created_at=_parse(now), updated_at=_parse(now),
            user_id=user_id, project=project, parent_run_id=parent_run_id,
            incognito=incognito,
        )

    # -- ownership helpers (Phase 3 builds on these) ----------------------- #
    async def set_run_project(self, run_id: str, project: str | None) -> None:
        def _op():
            with self._conn() as conn:
                conn.execute("UPDATE runs SET project=?, updated_at=? WHERE run_id=?",
                             (project, _now(), run_id))
        await asyncio.to_thread(_op)

    async def list_projects(self, user_id: str | None = None) -> list[str]:
        def _op():
            with self._conn() as conn:
                if user_id:
                    rows = conn.execute(
                        "SELECT DISTINCT project FROM runs WHERE project IS NOT NULL AND user_id=? ORDER BY project",
                        (user_id,),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        "SELECT DISTINCT project FROM runs WHERE project IS NOT NULL ORDER BY project"
                    ).fetchall()
                return [row[0] for row in rows]
        return await asyncio.to_thread(_op)

    async def mark_running(self, run_id: str) -> None:
        now = _now()

        def _op():
            with self._conn() as conn:
                conn.execute(
                    "UPDATE runs SET status='running', started_at=?, updated_at=?,"
                    " error=NULL WHERE run_id=?",
                    (now, now, run_id),
                )
        await asyncio.to_thread(_op)

    async def set_progress(self, run_id: str, progress: float, stage: str | None = None) -> None:
        now = _now()

        def _op():
            with self._conn() as conn:
                conn.execute(
                    "UPDATE runs SET progress=?, stage=COALESCE(?, stage), updated_at=?"
                    " WHERE run_id=?",
                    (max(0.0, min(1.0, progress)), stage, now, run_id),
                )
        await asyncio.to_thread(_op)

    async def set_result(self, run_id: str, result: ResearchResult) -> None:
        now = _now()
        payload = result.model_dump_json()
        metrics = result.metrics.model_dump_json()

        def _op():
            with self._conn() as conn:
                conn.execute(
                    "UPDATE runs SET status='complete', result_json=?, metrics_json=?,"
                    " tokens_total=?, source_count=?, confidence=?, progress=1.0,"
                    " completed_at=?, updated_at=?, error=NULL WHERE run_id=?",
                    (payload, metrics, result.metrics.tokens_total,
                     len(result.sources), result.critique.confidence,
                     now, now, run_id),
                )
        await asyncio.to_thread(_op)

    async def set_error(self, run_id: str, error: str, *, cancelled: bool = False) -> None:
        now = _now()
        status = "cancelled" if cancelled else "error"

        def _op():
            with self._conn() as conn:
                conn.execute(
                    "UPDATE runs SET status=?, error=?, completed_at=?, updated_at=?"
                    " WHERE run_id=?",
                    (status, error[:4000], now, now, run_id),
                )
        await asyncio.to_thread(_op)

    async def request_cancel(self, run_id: str) -> None:
        def _op():
            with self._conn() as conn:
                conn.execute("UPDATE runs SET cancel_requested=1 WHERE run_id=?", (run_id,))
        await asyncio.to_thread(_op)

    async def cancel_requested(self, run_id: str) -> bool:
        def _op():
            with self._conn() as conn:
                row = conn.execute(
                    "SELECT cancel_requested FROM runs WHERE run_id=?", (run_id,)
                ).fetchone()
                return bool(row and row["cancel_requested"])
        return await asyncio.to_thread(_op)

    async def get_run(self, run_id: str) -> RunEnvelope | None:
        def _op():
            with self._conn() as conn:
                return conn.execute("SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone()
        row = await asyncio.to_thread(_op)
        return self._row_to_envelope(row) if row else None

    async def get_latest(self) -> RunEnvelope | None:
        def _op():
            with self._conn() as conn:
                return conn.execute(
                    "SELECT * FROM runs WHERE status='complete'"
                    " ORDER BY completed_at DESC LIMIT 1"
                ).fetchone()
        row = await asyncio.to_thread(_op)
        return self._row_to_envelope(row) if row else None

    async def list_runs(self, limit: int = 30, status: str | None = None,
                        user_id: str | None = None,
                        project: str | None = None) -> list[RunSummary]:
        limit = max(1, min(100, limit))

        def _op():
            clauses, params = ["COALESCE(incognito, 0) = 0"], []
            if status:
                clauses.append("status=?"); params.append(status)
            if user_id:
                clauses.append("user_id=?"); params.append(user_id)
            if project:
                clauses.append("project=?"); params.append(project)
            where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
            with self._conn() as conn:
                return conn.execute(
                    f"SELECT * FROM runs{where} ORDER BY created_at DESC LIMIT ?",
                    (*params, limit),
                ).fetchall()

        rows = await asyncio.to_thread(_op)
        return [self._row_to_summary(row) for row in rows]

    async def delete_run(self, run_id: str) -> bool:
        def _op():
            with self._conn() as conn:
                cur = conn.execute("DELETE FROM runs WHERE run_id=?", (run_id,))
                conn.execute("DELETE FROM events WHERE run_id=?", (run_id,))
                return cur.rowcount > 0
        return await asyncio.to_thread(_op)

    async def counts(self) -> dict[str, int]:
        def _op():
            with self._conn() as conn:
                rows = conn.execute(
                    "SELECT status, COUNT(*) AS n FROM runs WHERE COALESCE(incognito,0)=0 GROUP BY status"
                ).fetchall()
                total = conn.execute("SELECT COUNT(*) FROM runs WHERE COALESCE(incognito,0)=0").fetchone()[0]
                return {row["status"]: row["n"] for row in rows}, total
        by_status, total = await asyncio.to_thread(_op)
        return {
            "total": total,
            "active": by_status.get("queued", 0) + by_status.get("running", 0),
            "complete": by_status.get("complete", 0),
            "error": by_status.get("error", 0),
            "cancelled": by_status.get("cancelled", 0),
        }

    async def purge_incognito(self, *, older_than_minutes: float = 15,
                              terminal_only: bool = True) -> int:
        """Delete incognito runs (and their events). Returns rows removed."""
        from datetime import datetime, timedelta, timezone
        cutoff = (datetime.now(tz=timezone.utc) - timedelta(minutes=older_than_minutes)).isoformat()

        def _op():
            with self._conn() as conn:
                if terminal_only:
                    cur = conn.execute(
                        "DELETE FROM runs WHERE incognito=1"
                        " AND status IN ('complete','error','cancelled')"
                        " AND COALESCE(completed_at, created_at) < ?",
                        (cutoff,),
                    )
                else:
                    cur = conn.execute("DELETE FROM runs WHERE incognito=1")
                removed = cur.rowcount
                conn.execute(
                    "DELETE FROM events WHERE run_id NOT IN (SELECT run_id FROM runs)"
                )
                return removed
        return await asyncio.to_thread(_op)

    async def recover_interrupted(self) -> int:
        """Runs that were mid-flight when the process died can never resume."""
        now = _now()

        def _op():
            with self._conn() as conn:
                cur = conn.execute(
                    "UPDATE runs SET status='error', error=?, completed_at=?, updated_at=?"
                    " WHERE status='running'",
                    ("Interrupted by server restart.", now, now),
                )
                return cur.rowcount
        return await asyncio.to_thread(_op)

    # -- users & sessions -------------------------------------------------- #
    async def create_user(self, *, user_id: str, email: str, password_hash: str,
                          display_name: str = "", role: str = "user") -> dict | None:
        def _op():
            with self._conn() as conn:
                try:
                    conn.execute(
                        "INSERT INTO users (id, email, password_hash, display_name, role, created_at)"
                        " VALUES (?, ?, ?, ?, ?, ?)",
                        (user_id, email.lower(), password_hash, display_name, role, _now()),
                    )
                except sqlite3.IntegrityError:
                    return None
                return self._user_by_id(conn, user_id)
        return await asyncio.to_thread(_op)

    @staticmethod
    def _user_by_id(conn, user_id: str) -> dict | None:
        row = conn.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
        return dict(row) if row else None

    async def update_password(self, user_id: str, password_hash: str) -> bool:
        def _op():
            with self._conn() as conn:
                cur = conn.execute(
                    "UPDATE users SET password_hash=? WHERE id=?", (password_hash, user_id),
                )
                return cur.rowcount > 0
        return await asyncio.to_thread(_op)

    async def get_user_by_email(self, email: str) -> dict | None:
        def _op():
            with self._conn() as conn:
                row = conn.execute("SELECT * FROM users WHERE email=?",
                                   (email.lower(),)).fetchone()
                return dict(row) if row else None
        return await asyncio.to_thread(_op)

    async def get_user(self, user_id: str) -> dict | None:
        def _op():
            with self._conn() as conn:
                return self._user_by_id(conn, user_id)
        return await asyncio.to_thread(_op)

    async def count_users(self) -> int:
        def _op():
            with self._conn() as conn:
                return int(conn.execute("SELECT COUNT(*) FROM users").fetchone()[0])
        return await asyncio.to_thread(_op)

    async def create_session(self, *, token_hash: str, user_id: str,
                             expires_at: float, ip: str | None = None,
                             user_agent: str | None = None) -> None:
        def _op():
            with self._conn() as conn:
                conn.execute(
                    "INSERT INTO sessions (token_hash, user_id, created_at, expires_at, ip, user_agent)"
                    " VALUES (?, ?, ?, ?, ?, ?)",
                    (token_hash, user_id, _now(), expires_at, ip, (user_agent or "")[:300]),
                )
        await asyncio.to_thread(_op)

    async def get_session_user(self, token_hash: str) -> dict | None:
        def _op():
            with self._conn() as conn:
                row = conn.execute(
                    "SELECT u.* FROM sessions s JOIN users u ON u.id = s.user_id"
                    " WHERE s.token_hash=? AND s.expires_at > ?",
                    (token_hash, time.time()),
                ).fetchone()
                return dict(row) if row else None
        return await asyncio.to_thread(_op)

    async def delete_session(self, token_hash: str) -> None:
        def _op():
            with self._conn() as conn:
                conn.execute("DELETE FROM sessions WHERE token_hash=?", (token_hash,))
        await asyncio.to_thread(_op)

    # -- share links ------------------------------------------------------- #
    async def create_share(self, *, token_hash: str, run_id: str,
                           created_by: str | None, expires_at: float) -> None:
        def _op():
            with self._conn() as conn:
                conn.execute(
                    "INSERT INTO shares (token_hash, run_id, created_by, expires_at, created_at)"
                    " VALUES (?, ?, ?, ?, ?)",
                    (token_hash, run_id, created_by, expires_at, _now()),
                )
        await asyncio.to_thread(_op)

    async def get_share_run(self, token_hash: str) -> RunEnvelope | None:
        def _op():
            with self._conn() as conn:
                row = conn.execute(
                    "SELECT r.* FROM shares s JOIN runs r ON r.run_id = s.run_id"
                    " WHERE s.token_hash=? AND s.expires_at > ?",
                    (token_hash, time.time()),
                ).fetchone()
                return self._row_to_envelope(row) if row else None
        return await asyncio.to_thread(_op)

    async def delete_share(self, token_hash: str) -> bool:
        def _op():
            with self._conn() as conn:
                cur = conn.execute("DELETE FROM shares WHERE token_hash=?", (token_hash,))
                return cur.rowcount > 0
        return await asyncio.to_thread(_op)

    # -- BYOK user providers ----------------------------------------------- #
    async def create_user_provider(self, *, provider_id: str, user_id: str, name: str,
                                   kind: str, base_url: str, api_key_enc: str,
                                   model: str, models: dict | None = None,
                                   priority: int = 10) -> dict:
        now = _now()
        def _op():
            with self._conn() as conn:
                conn.execute(
                    "INSERT INTO user_providers (id, user_id, name, kind, base_url, api_key_enc,"
                    " model, models_json, priority, enabled, created_at, updated_at)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)",
                    (provider_id, user_id, name, kind, base_url, api_key_enc, model,
                     json.dumps(models or {}), priority, now, now),
                )
                row = conn.execute("SELECT * FROM user_providers WHERE id=?", (provider_id,)).fetchone()
                return dict(row)
        return await asyncio.to_thread(_op)

    async def list_user_providers(self, user_id: str) -> list[dict]:
        def _op():
            with self._conn() as conn:
                rows = conn.execute(
                    "SELECT * FROM user_providers WHERE user_id=? ORDER BY priority, created_at",
                    (user_id,),
                ).fetchall()
                return [dict(r) for r in rows]
        return await asyncio.to_thread(_op)

    async def get_user_provider(self, provider_id: str, user_id: str) -> dict | None:
        def _op():
            with self._conn() as conn:
                row = conn.execute(
                    "SELECT * FROM user_providers WHERE id=? AND user_id=?",
                    (provider_id, user_id),
                ).fetchone()
                return dict(row) if row else None
        return await asyncio.to_thread(_op)

    async def delete_user_provider(self, provider_id: str, user_id: str) -> bool:
        def _op():
            with self._conn() as conn:
                cur = conn.execute(
                    "DELETE FROM user_providers WHERE id=? AND user_id=?",
                    (provider_id, user_id),
                )
                return cur.rowcount > 0
        return await asyncio.to_thread(_op)

    # -- events ------------------------------------------------------------ #
    async def append_event(self, event: AgentEvent) -> int:
        async with self._write_lock:
            def _op():
                with self._conn() as conn:
                    row = conn.execute(
                        "SELECT COALESCE(MAX(seq), 0) + 1 FROM events WHERE run_id=?",
                        (event.run_id,),
                    ).fetchone()
                    seq = int(row[0])
                    conn.execute(
                        "INSERT INTO events (run_id, seq, ts, type, agent, status, message, data_json)"
                        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                        (event.run_id, seq, event.ts, event.type, event.agent,
                         event.status, event.message,
                         json.dumps(event.data, ensure_ascii=False) if event.data else None),
                    )
                    return seq
            return await asyncio.to_thread(_op)

    async def get_events(self, run_id: str, after_seq: int = 0, limit: int = 500) -> list[AgentEvent]:
        def _op():
            with self._conn() as conn:
                return conn.execute(
                    "SELECT * FROM events WHERE run_id=? AND seq>? ORDER BY seq ASC LIMIT ?",
                    (run_id, after_seq, max(1, min(2000, limit))),
                ).fetchall()

        rows = await asyncio.to_thread(_op)
        return [
            AgentEvent(
                run_id=row["run_id"], seq=row["seq"], ts=row["ts"], type=row["type"],
                agent=row["agent"], status=row["status"], message=row["message"],
                data=json.loads(row["data_json"]) if row["data_json"] else None,
            )
            for row in rows
        ]

    # -- cache ------------------------------------------------------------- #
    async def cache_get(self, key: str) -> Any | None:
        now = time.time()

        def _op():
            with self._conn() as conn:
                return conn.execute(
                    "SELECT value, expires_at FROM cache WHERE key=?", (key,)
                ).fetchone()

        row = await asyncio.to_thread(_op)
        if not row or row["expires_at"] < now:
            return None
        try:
            return json.loads(row["value"])
        except json.JSONDecodeError:
            return None

    async def cache_set(self, key: str, value: Any, ttl: int) -> None:
        now = time.time()
        payload = json.dumps(value, ensure_ascii=False)

        def _op():
            with self._conn() as conn:
                conn.execute(
                    "INSERT INTO cache (key, value, expires_at, created_at) VALUES (?, ?, ?, ?)"
                    " ON CONFLICT(key) DO UPDATE SET value=excluded.value,"
                    " expires_at=excluded.expires_at, created_at=excluded.created_at",
                    (key, payload, now + ttl, now),
                )
        await asyncio.to_thread(_op)

    async def cache_prune(self) -> int:
        now = time.time()

        def _op():
            with self._conn() as conn:
                cur = conn.execute("DELETE FROM cache WHERE expires_at < ?", (now,))
                return cur.rowcount
        return await asyncio.to_thread(_op)

    # -- mappers ----------------------------------------------------------- #
    def _row_to_envelope(self, row: sqlite3.Row) -> RunEnvelope:
        result = None
        if row["result_json"]:
            try:
                result = ResearchResult.model_validate_json(row["result_json"])
            except Exception:
                result = None
        return RunEnvelope(
            run_id=row["run_id"],
            question=row["question"],
            options=RunOptions.model_validate_json(row["options_json"]),
            mode=row["mode"],
            status=row["status"],
            progress=row["progress"],
            stage=row["stage"],
            created_at=_parse(row["created_at"]),
            updated_at=_parse(row["updated_at"]),
            started_at=_parse(row["started_at"]) if row["started_at"] else None,
            completed_at=_parse(row["completed_at"]) if row["completed_at"] else None,
            error=row["error"],
            result=result,
            user_id=row["user_id"] if "user_id" in row.keys() else None,
            project=row["project"] if "project" in row.keys() else None,
            parent_run_id=row["parent_run_id"] if "parent_run_id" in row.keys() else None,
            incognito=bool(row["incognito"]) if "incognito" in row.keys() else False,
        )

    def _row_to_summary(self, row: sqlite3.Row) -> RunSummary:
        options = RunOptions.model_validate_json(row["options_json"])
        return RunSummary(
            run_id=row["run_id"],
            question=row["question"],
            status=row["status"],
            mode=row["mode"],
            depth=options.depth,
            progress=row["progress"],
            created_at=_parse(row["created_at"]),
            completed_at=_parse(row["completed_at"]) if row["completed_at"] else None,
            error=row["error"],
            tokens_total=row["tokens_total"],
            source_count=row["source_count"],
            confidence=row["confidence"],
            user_id=row["user_id"] if "user_id" in row.keys() else None,
            project=row["project"] if "project" in row.keys() else None,
            parent_run_id=row["parent_run_id"] if "parent_run_id" in row.keys() else None,
            incognito=bool(row["incognito"]) if "incognito" in row.keys() else False,
        )


def _now() -> str:
    from datetime import datetime, timezone
    return datetime.now(tz=timezone.utc).isoformat()


def _parse(value: str):
    from datetime import datetime
    return datetime.fromisoformat(value)
