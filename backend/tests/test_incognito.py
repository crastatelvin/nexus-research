"""Incognito lifecycle: hidden from lists, readable directly, purgeable."""
from __future__ import annotations

import asyncio

from nexus.config import Settings
from nexus.db import Store
from nexus.models import RunOptions
from tests.conftest import wait_for_run


def test_incognito_run_hidden_then_purged(client):
    created = client.post("/api/runs", json={
        "question": "Off the record question?", "depth": "quick", "mode": "demo",
        "incognito": True})
    assert created.status_code == 202, created.text
    run_id = created.json()["run_id"]

    payload = wait_for_run(client, run_id)
    assert payload["status"] == "complete"
    assert payload["incognito"] is True

    listed = [row["run_id"] for row in client.get("/api/runs").json()]
    assert run_id not in listed
    assert client.get("/api/projects").json()["projects"] == []

    # direct fetch still works while the run lives
    assert client.get(f"/api/runs/{run_id}").status_code == 200


def test_purge_incognito_removes_terminal_rows(tmp_path):
    db_path = tmp_path / "purge.sqlite"
    store = Store(Settings(db_path=db_path, providers=[]))

    async def _go():
        await store.init()
        await store.create_run(run_id="inc-1", question="Secret?",
                               options=RunOptions(incognito=True), mode="demo",
                               incognito=True)
        await store.create_run(run_id="keep-1", question="Public?",
                               options=RunOptions(), mode="demo")
        # mark inc-1 terminal in the past via set_error (completed_at = now)
        await store.set_error("inc-1", "done", cancelled=True)
        removed = await store.purge_incognito(older_than_minutes=0)
        assert removed == 1
        assert await store.get_run("inc-1") is None
        assert await store.get_run("keep-1") is not None

    asyncio.run(_go())
