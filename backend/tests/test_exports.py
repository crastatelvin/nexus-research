"""Export formats: html/txt/zip are real downloads with expected members."""
from __future__ import annotations

import zipfile
from io import BytesIO

from tests.conftest import wait_for_run


def _completed(client):
    created = client.post("/api/runs", json={
        "question": "Export format probe?", "depth": "quick", "mode": "demo"})
    payload = wait_for_run(client, created.json()["run_id"])
    return payload["run_id"]


def test_html_export(client):
    run_id = _completed(client)
    resp = client.get(f"/api/runs/{run_id}/export?format=html")
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"].startswith("text/html")
    body = resp.text
    assert "<title>" in body and "Evidence ledger" in body
    assert "v-supported" in body  # demo claims are all supported


def test_txt_export(client):
    run_id = _completed(client)
    resp = client.get(f"/api/runs/{run_id}/export?format=txt")
    assert resp.status_code == 200
    assert "EXECUTIVE SUMMARY" in resp.text
    assert "http" in resp.text  # source URLs present


def test_zip_export_contains_all_formats(client):
    run_id = _completed(client)
    resp = client.get(f"/api/runs/{run_id}/export?format=zip")
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "application/zip"
    names = set(zipfile.ZipFile(BytesIO(resp.content)).namelist())
    assert {"brief.md", "brief.html", "brief.txt", "result.json",
            "findings.csv", "bibliography.bibtex", "sources.json"} <= names


def test_unknown_format_rejected(client):
    run_id = _completed(client)
    resp = client.get(f"/api/runs/{run_id}/export?format=docx")
    assert resp.status_code == 400
