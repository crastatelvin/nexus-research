"""Auth tests: register/login/logout cycle, isolation, off-mode regression."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from nexus.api import create_app
from nexus.config import Settings


@pytest.fixture()
def auth_client(tmp_path):
    settings = Settings(
        db_path=tmp_path / "auth.sqlite", providers=[], api_key="",
        auth_mode="users", demo_event_delay_ms=0, rate_limit_per_minute=10_000,
        allow_private_networks=True, respect_robots=False, cors_origins=["*"],
    )
    with TestClient(create_app(settings)) as client:
        yield client


def _register(client: TestClient, email: str, password: str = "correct horse battery"):
    return client.post("/api/auth/register", json={"email": email, "password": password,
                                                   "display_name": email.split("@")[0]})


def _csrf(client: TestClient) -> dict:
    return {"X-CSRF-Token": client.cookies.get("nexus_csrf", "")}


def test_register_login_logout_cycle(auth_client):
    assert auth_client.get("/api/auth/me").json()["user"] is None
    assert auth_client.get("/api/runs").status_code == 401

    resp = _register(auth_client, "ada@example.com")
    assert resp.status_code == 200, resp.text
    me = resp.json()["user"]
    assert me["email"] == "ada@example.com"
    assert me["role"] == "admin"  # first user becomes admin
    assert auth_client.get("/api/auth/me").json()["user"]["id"] == me["id"]
    assert auth_client.get("/api/runs").status_code == 200

    duplicate = _register(auth_client, "ada@example.com")
    assert duplicate.status_code == 409

    assert auth_client.post("/api/auth/logout").status_code == 200
    assert auth_client.get("/api/auth/me").json()["user"] is None
    assert auth_client.get("/api/runs").status_code == 401

    wrong = auth_client.post("/api/auth/login", json={"email": "ada@example.com", "password": "nope-nope"})
    assert wrong.status_code == 401
    ok = auth_client.post("/api/auth/login", json={"email": "ada@example.com",
                                                   "password": "correct horse battery"})
    assert ok.status_code == 200
    assert auth_client.get("/api/runs").status_code == 200


def test_users_are_isolated(auth_client):
    from tests.conftest import wait_for_run

    _register(auth_client, "owner@example.com")
    created = auth_client.post("/api/runs", json={
        "question": "Isolation probe?", "depth": "quick", "mode": "demo"}, headers=_csrf(auth_client))
    assert created.status_code == 202, created.text
    run_id = created.json()["run_id"]
    wait_for_run(auth_client, run_id)
    auth_client.post("/api/auth/logout")

    other = TestClient(auth_client.app)
    resp = other.post("/api/auth/register", json={"email": "guest@example.com",
                                                  "password": "another strong pass"})
    assert resp.status_code == 200
    assert resp.json()["user"]["role"] == "user"
    # someone else's run is invisible: direct fetch 404s, list excludes it
    assert other.get(f"/api/runs/{run_id}").status_code == 404
    assert other.get(f"/api/runs/{run_id}/export?format=md").status_code == 404
    ids = [row["run_id"] for row in other.get("/api/runs").json()]
    assert run_id not in ids


def test_off_mode_needs_no_login(tmp_path):
    settings = Settings(db_path=tmp_path / "off.sqlite", providers=[], api_key="",
                        auth_mode="off",
                        demo_event_delay_ms=0, rate_limit_per_minute=10_000)
    assert settings.auth_mode == "off"
    with TestClient(create_app(settings)) as client:
        assert client.get("/api/runs").status_code == 200
        assert client.get("/api/auth/me").json() == {"user": None, "auth_mode": "off"}
        assert client.post("/api/auth/login", json={"email": "a@b.co", "password": "whatever123"}).status_code == 400
