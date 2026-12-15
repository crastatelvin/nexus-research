"""BYOK: per-user encrypted provider keys, isolation, router selection."""
from __future__ import annotations

import asyncio
import sqlite3

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel

from nexus.api import create_app
from nexus.auth import decrypt_secret, encrypt_secret, resolve_secret_key
from nexus.config import Settings
from nexus.llm import CURRENT_USER, LLMRouter


@pytest.fixture()
def byok_client(tmp_path):
    settings = Settings(
        db_path=tmp_path / "byok.sqlite", providers=[], api_key="",
        auth_mode="users", secret_key="test-secret-for-byok",
        demo_event_delay_ms=0, rate_limit_per_minute=10_000,
        allow_private_networks=True, respect_robots=False, cors_origins=["*"],
    )
    with TestClient(create_app(settings)) as client:
        yield client, settings


def _register(client, email):
    resp = client.post("/api/auth/register", json={
        "email": email, "password": "correct horse battery"})
    assert resp.status_code == 200, resp.text
    return resp.json()["user"]


def _csrf(client):
    return {"X-CSRF-Token": client.cookies.get("nexus_csrf", "")}


def _add_provider(client, key="sk-user-secret-1234"):
    resp = client.post("/api/user-providers", headers=_csrf(client), json={
        "name": "my-router", "kind": "openai", "base_url": "https://router.example.com/v1",
        "api_key": key, "model": "some-model",
    })
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_byok_create_masks_key_and_encrypts_at_rest(byok_client):
    client, settings = byok_client
    user = _register(client, "owner@example.com")
    created = _add_provider(client)
    assert created["key_hint"] == "••••1234"
    assert "sk-user-secret" not in str(created)
    listed = client.get("/api/user-providers").json()["providers"]
    assert len(listed) == 1 and "sk-user-secret" not in str(listed)

    conn = sqlite3.connect(settings.db_path)
    raw = conn.execute("SELECT api_key_enc FROM user_providers WHERE user_id=?",
                       (user["id"],)).fetchone()[0]
    conn.close()
    assert raw != "sk-user-secret-1234"
    assert decrypt_secret(raw, resolve_secret_key(settings)) == "sk-user-secret-1234"


def test_byok_isolation_between_users(byok_client):
    client, _settings = byok_client
    _register(client, "a@example.com")
    mine = _add_provider(client)
    client.post("/api/auth/logout")

    other = TestClient(client.app)
    _register(other, "b@example.com")
    assert other.get("/api/user-providers").json()["providers"] == []
    assert other.request("DELETE", f"/api/user-providers/{mine['id']}",
                         headers=_csrf(other)).status_code == 404
    # owner still sees it
    client.post("/api/auth/login", json={"email": "a@example.com",
                                         "password": "correct horse battery"})
    assert len(client.get("/api/user-providers").json()["providers"]) == 1


class _Probe(BaseModel):
    ok: bool = True
    message: str = ""


def test_router_uses_user_byok_key(tmp_path):
    settings = Settings(db_path=tmp_path / "router.sqlite", providers=[],
                        secret_key="test-secret-for-byok")
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["auth"] = request.headers.get("authorization")
        seen["url"] = str(request.url)
        return httpx.Response(200, json={
            "choices": [{"message": {"content": '{"ok": true, "message": "hi"}'}}],
            "usage": {"prompt_tokens": 3, "completion_tokens": 2},
        })

    async def _go():
        from nexus.db import Store
        store = Store(settings)
        await store.init()
        await store.create_user_provider(
            provider_id="p1", user_id="user-1", name="mine",
            kind="openai", base_url="https://router.example.com/v1",
            api_key_enc=encrypt_secret("sk-user-secret-1234", "test-secret-for-byok"),
            model="some-model",
        )
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            router = LLMRouter(settings, http, None, store)
            token = CURRENT_USER.set("user-1")
            try:
                out = await router.generate_json(
                    schema=_Probe, prompt="Say ok.", system="JSON only.",
                    agent="probe", temperature=0.0, max_tokens=48,
                )
            finally:
                CURRENT_USER.reset(token)
            assert out.ok and out.message == "hi"
            # without the contextvar there is no provider at all
            with pytest.raises(Exception):
                await router.generate_json(
                    schema=_Probe, prompt="Say ok.", agent="probe", max_tokens=48,
                )

    asyncio.run(_go())
    assert seen["auth"] == "Bearer sk-user-secret-1234"
    assert "router.example.com" in seen["url"]
