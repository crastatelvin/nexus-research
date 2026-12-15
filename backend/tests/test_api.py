from __future__ import annotations

from conftest import wait_for_run

QUESTION = "How are research teams using AI in due diligence?"


def test_health_and_config(client):
    health = client.get("/api/health")
    assert health.status_code == 200
    body = health.json()
    assert body["status"] == "ok"
    assert body["llm_configured"] is False

    config = client.get("/api/config").json()
    assert "duckduckgo" in config["engines_runtime"]
    assert config["depths"] == ["quick", "standard", "deep", "exhaustive"]
    assert config["auth_required"] is False


def test_demo_run_end_to_end(client):
    response = client.post("/api/runs", json={"question": QUESTION, "mode": "demo"})
    assert response.status_code == 202, response.text
    run_id = response.json()["run_id"]

    run = wait_for_run(client, run_id)
    assert run["status"] == "complete", run
    result = run["result"]
    assert result["mode"] == "demo"
    assert len(result["sources"]) >= 4
    assert len(result["findings"]) >= 4
    assert result["report"]["executive_summary"]
    assert result["report"]["citations"]
    assert result["verification"]["claims_total"] >= 1
    assert result["verification"]["supported"] >= 1
    assert result["critique"]["confidence"] in {"HIGH", "MEDIUM", "LOW"}
    assert result["metrics"]["tokens_total"] == 0
    assert any("Demo mode" in warning for warning in result["warnings"])
    assert result["report"]["key_findings"]


def test_event_log_is_ordered_and_replayable(client):
    response = client.post("/api/runs", json={"question": QUESTION, "mode": "demo", "depth": "quick"})
    run_id = response.json()["run_id"]
    wait_for_run(client, run_id)

    events = client.get(f"/api/runs/{run_id}/events.json").json()
    assert events, "expected events"
    assert events[0]["type"] == "run_started"
    assert events[-1]["type"] == "complete"
    seqs = [event["seq"] for event in events]
    assert seqs == sorted(seqs)
    assert seqs == list(range(1, len(seqs) + 1))

    tail = client.get(f"/api/runs/{run_id}/events.json?after={seqs[-2]}").json()
    assert len(tail) == 1
    assert tail[0]["type"] == "complete"


def test_exports(client):
    response = client.post("/api/runs", json={"question": QUESTION, "mode": "demo", "depth": "quick"})
    run_id = response.json()["run_id"]
    wait_for_run(client, run_id)

    markdown = client.get(f"/api/runs/{run_id}/export?format=md")
    assert markdown.status_code == 200
    assert "## Executive Summary" in markdown.text
    assert "## Verification" in markdown.text
    assert "nexus-" in markdown.headers["content-disposition"]

    csv_response = client.get(f"/api/runs/{run_id}/export?format=csv")
    assert csv_response.status_code == 200
    assert csv_response.text.splitlines()[0] == "id,statement,confidence,sources,quote,verdict,support"

    bib = client.get(f"/api/runs/{run_id}/export?format=bibtex")
    assert bib.status_code == 200
    assert "@misc{" in bib.text
    assert bib.text.count("@misc{") == 4

    as_json = client.get(f"/api/runs/{run_id}/export?format=json").json()
    assert as_json["run_id"] == run_id


def test_legacy_routes_still_work(client):
    response = client.post("/research", json={"question": QUESTION, "mode": "demo", "depth": "quick"})
    assert response.status_code == 202
    run_id = response.json()["run_id"]
    wait_for_run(client, run_id)

    assert client.get(f"/research/{run_id}").status_code == 200
    assert client.get("/latest").json()["run_id"] == run_id
    status = client.get("/status").json()
    assert status["completed_runs"] >= 1


def test_live_mode_requires_provider(client):
    response = client.post("/api/runs", json={"question": QUESTION, "mode": "live"})
    assert response.status_code == 400
    assert "LLM provider" in response.json()["detail"]


def test_unknown_run_and_delete(client):
    assert client.get("/api/runs/does-not-exist").status_code == 404
    assert client.delete("/api/runs/does-not-exist").status_code == 404

    response = client.post("/api/runs", json={"question": QUESTION, "mode": "demo", "depth": "quick"})
    run_id = response.json()["run_id"]
    wait_for_run(client, run_id)
    deleted = client.delete(f"/api/runs/{run_id}")
    assert deleted.status_code == 200
    assert client.get(f"/api/runs/{run_id}").status_code == 404


def test_cancel_is_idempotent(client):
    response = client.post("/api/runs", json={"question": QUESTION, "mode": "demo", "depth": "quick"})
    run_id = response.json()["run_id"]
    first = client.post(f"/api/runs/{run_id}/cancel")
    assert first.status_code == 200
    run = wait_for_run(client, run_id)
    assert run["status"] in {"cancelled", "complete"}
    second = client.post(f"/api/runs/{run_id}/cancel")
    assert second.json()["cancelled"] is False


def test_websocket_broadcast(client):
    with client.websocket_connect("/ws") as socket:
        hello = socket.receive_json()
        assert hello["type"] == "hello"

        response = client.post("/api/runs", json={"question": QUESTION, "mode": "demo", "depth": "quick"})
        run_id = response.json()["run_id"]

        seen: list[str] = []
        for _ in range(400):
            message = socket.receive_json()
            if message.get("run_id") != run_id:
                continue
            seen.append(message["type"])
            if message["type"] == "complete":
                break

        assert seen[0] == "run_started"
        assert "stage_completed" in seen
        assert seen[-1] == "complete"


def test_auth_required_when_key_set(tmp_path):
    from fastapi.testclient import TestClient
    from nexus.api import create_app
    from nexus.config import Settings

    settings = Settings(
        db_path=tmp_path / "auth.sqlite", providers=[], api_key="secret-key",
        demo_event_delay_ms=0, rate_limit_per_minute=10_000,
    )
    app = create_app(settings)
    with TestClient(app) as client:
        assert client.get("/api/health").status_code == 200
        assert client.get("/api/runs").status_code == 401
        assert client.get("/api/runs", headers={"Authorization": "Bearer wrong"}).status_code == 401
        assert client.get("/api/runs", headers={"Authorization": "Bearer secret-key"}).status_code == 200
        assert client.get("/api/runs?api_key=secret-key").status_code == 200
