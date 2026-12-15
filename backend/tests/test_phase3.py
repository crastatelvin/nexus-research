"""Phase 3: queueing, batch creation, projects, bundle round-trip, follow-ups."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from nexus.api import create_app
from nexus.config import Settings
from tests.conftest import wait_for_run


@pytest.fixture()
def queued_client(tmp_path):
    settings = Settings(
        db_path=tmp_path / "queue.sqlite", providers=[], api_key="", auth_mode="off",
        cors_origins=["*"], demo_event_delay_ms=0, respect_robots=False,
        allow_private_networks=True, rate_limit_per_minute=10_000,
        max_concurrent_runs=1,
    )
    with TestClient(create_app(settings)) as client:
        yield client


def test_batch_creates_multiple_runs(queued_client):
    resp = queued_client.post("/api/runs/batch", json={
        "questions": ["First batch question?", "Second batch question?"],
        "depth": "quick", "mode": "demo", "project": "BatchProj",
    })
    assert resp.status_code == 202, resp.text
    created = resp.json()
    assert len(created) == 2
    statuses = {row["status"] for row in created}
    assert statuses <= {"running", "queued"}
    assert "queued" in statuses  # cap is 1, so exactly one must wait

    for row in created:
        payload = wait_for_run(queued_client, row["run_id"])
        assert payload["status"] == "complete"
        assert payload["project"] == "BatchProj"

    projects = queued_client.get("/api/projects").json()["projects"]
    assert "BatchProj" in projects
    filtered = queued_client.get("/api/runs?project=BatchProj").json()
    assert len(filtered) == 2


def test_tiers_are_honored_in_options(queued_client):
    resp = queued_client.post("/api/runs", json={
        "question": "Tier honoring probe?", "depth": "quick", "mode": "demo",
        "tiers": ["academic", "code"]})
    assert resp.status_code == 202
    run = queued_client.get(f"/api/runs/{resp.json()['run_id']}").json()
    assert run["options"]["tiers"] == ["academic", "code"]


def test_bundle_round_trip_and_followup(queued_client):
    created = queued_client.post("/api/runs", json={
        "question": "Bundle me please?", "depth": "quick", "mode": "demo"})
    run_id = created.json()["run_id"]
    wait_for_run(queued_client, run_id)

    bundle_resp = queued_client.get(f"/api/runs/{run_id}/export?format=bundle")
    assert bundle_resp.status_code == 200, bundle_resp.text
    bundle = bundle_resp.json()
    assert bundle["format"] == "nexus-bundle-v1"

    imported = queued_client.post("/api/runs/import", json={"bundle": bundle})
    assert imported.status_code == 201, imported.text
    assert imported.json()["status"] == "complete"
    imported_run = queued_client.get(f"/api/runs/{imported.json()['run_id']}").json()
    assert imported_run["result"]["question"] == "Bundle me please?"

    follow = queued_client.post(f"/api/runs/{run_id}/followup",
                                json={"question": "And what about risks?"})
    assert follow.status_code == 202, follow.text
    follow_run = queued_client.get(f"/api/runs/{follow.json()['run_id']}").json()
    assert follow_run["parent_run_id"] == run_id
    assert follow_run["question"] == "And what about risks?"


def test_migrates_pre_v4_database(tmp_path):
    """A v3-era DB (no user_id column) must migrate cleanly on boot."""
    import sqlite3

    from nexus.config import Settings
    from nexus.db import Store
    from nexus.models import RunOptions

    db_path = tmp_path / "old.sqlite"
    conn = sqlite3.connect(db_path)
    conn.execute(
        "CREATE TABLE runs (run_id TEXT PRIMARY KEY, question TEXT NOT NULL,"
        " options_json TEXT NOT NULL, mode TEXT NOT NULL, status TEXT NOT NULL,"
        " progress REAL NOT NULL DEFAULT 0, stage TEXT, created_at TEXT NOT NULL,"
        " updated_at TEXT NOT NULL, started_at TEXT, completed_at TEXT, error TEXT,"
        " result_json TEXT, metrics_json TEXT, tokens_total INTEGER NOT NULL DEFAULT 0,"
        " source_count INTEGER NOT NULL DEFAULT 0, confidence TEXT,"
        " cancel_requested INTEGER NOT NULL DEFAULT 0)"
    )
    conn.commit(); conn.close()

    store = Store(Settings(db_path=db_path, providers=[]))

    async def _go():
        await store.init()
        await store.create_run(run_id="old-1", question="Legacy?", options=RunOptions(), mode="demo")
        rows = await store.list_runs()
        assert rows and rows[0].run_id == "old-1"

    import asyncio
    asyncio.run(_go())


def test_share_link_public_and_revocable(queued_client):
    from tests.conftest import wait_for_run

    created = queued_client.post("/api/runs", json={
        "question": "Shareable question?", "depth": "quick", "mode": "demo"})
    run_id = created.json()["run_id"]
    wait_for_run(queued_client, run_id)

    share = queued_client.post(f"/api/runs/{run_id}/share")
    assert share.status_code == 200, share.text
    token = share.json()["token"]

    # a fresh client (no cookies) can read the shared brief publicly
    anon = TestClient(queued_client.app)
    resp = anon.get(f"/api/shared/{token}")
    assert resp.status_code == 200
    assert resp.json()["result"]["question"] == "Shareable question?"

    assert queued_client.delete(f"/api/shared/{token}").status_code == 200
    assert anon.get(f"/api/shared/{token}").status_code == 404


def test_cancel_queued_run(queued_client):
    first = queued_client.post("/api/runs", json={
        "question": "Blocker question one?", "depth": "quick", "mode": "demo"})
    second = queued_client.post("/api/runs", json={
        "question": "Queued question two?", "depth": "quick", "mode": "demo"})
    assert second.json()["status"] == "queued"
    resp = queued_client.post(f"/api/runs/{second.json()['run_id']}/cancel")
    assert resp.json()["status"] == "cancelled"
    payload = queued_client.get(f"/api/runs/{second.json()['run_id']}").json()
    assert payload["status"] == "cancelled"
    wait_for_run(queued_client, first.json()["run_id"])
