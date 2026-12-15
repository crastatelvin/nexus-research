from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from nexus.api import create_app
from nexus.config import Settings


@pytest.fixture()
def settings(tmp_path):
    return Settings(
        db_path=tmp_path / "nexus-test.sqlite",
        providers=[],
        api_key="",
        auth_mode="off",
        cors_origins=["*"],
        demo_event_delay_ms=0,
        respect_robots=False,
        allow_private_networks=True,
        rate_limit_per_minute=10_000,
    )


@pytest.fixture()
def client(settings):
    app = create_app(settings)
    with TestClient(app) as test_client:
        yield test_client


def wait_for_run(client: TestClient, run_id: str, timeout: float = 25.0) -> dict:
    deadline = time.monotonic() + timeout
    payload: dict = {}
    while time.monotonic() < deadline:
        response = client.get(f"/api/runs/{run_id}")
        assert response.status_code == 200, response.text
        payload = response.json()
        if payload["status"] in {"complete", "error", "cancelled"}:
            return payload
        time.sleep(0.05)
    raise AssertionError(f"run {run_id} did not finish: {payload}")
