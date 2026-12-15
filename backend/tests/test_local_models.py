"""Local-runtime discovery tests (fake transport, no sockets)."""
from __future__ import annotations

import asyncio
import json as _json

from nexus.config import Settings, _providers_from_env
from nexus.llm import discover_local_providers


class _Resp:
    def __init__(self, status=200, payload=None):
        self.status_code = status
        self._payload = payload or {}

    def json(self):
        return self._payload


class FakeClient:
    """Answers /models only for Ollama + one custom candidate prefix."""

    def __init__(self, live: dict[str, list[str]]):
        self.live = live  # base prefix -> model ids

    async def get(self, url, timeout=None, headers=None):
        for base, models in self.live.items():
            if url.startswith(base):
                return _Resp(200, {"data": [{"id": m} for m in models]})
        raise ConnectionError("closed")


def test_discover_registers_answering_locals_only():
    settings = Settings(providers=[])
    client = FakeClient({"http://127.0.0.1:11434/v1": ["qwen2.5:14b", "llama3.1:8b"]})
    found = asyncio.run(discover_local_providers(settings, client))
    assert [p.name for p in found] == ["ollama"]
    assert found[0].model == "qwen2.5:14b"
    assert found[0].json_mode is False  # local runtimes: prompt-driven JSON


def test_discover_skips_already_configured():
    from nexus.config import ProviderConfig
    settings = Settings(providers=[
        ProviderConfig(name="ollama", base_url="http://127.0.0.1:11434/v1", model="mine"),
    ])
    client = FakeClient({"http://127.0.0.1:11434/v1": ["other"]})
    found = asyncio.run(discover_local_providers(settings, client))
    assert all(p.name != "ollama" for p in found)


def test_discover_nothing_answers():
    settings = Settings(providers=[])
    found = asyncio.run(discover_local_providers(settings, FakeClient({})))
    assert found == []


def test_local_env_presets(monkeypatch):
    for key in ("NEXUS_PROVIDERS", "NEXUS_LLM_BASE_URL", "OPENAI_BASE_URL", "GROQ_BASE_URL",
                "NEXUS_LLM_API_KEY", "OPENAI_API_KEY", "GROQ_API_KEY", "ANTHROPIC_API_KEY",
                "GEMINI_API_KEY", "GOOGLE_API_KEY", "COHERE_API_KEY", "NEXUS_OLLAMA_ENABLED"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("LMSTUDIO_BASE_URL", "http://127.0.0.1:1234/v1")
    monkeypatch.setenv("LMSTUDIO_MODEL", "local-model-x")
    monkeypatch.setenv("OLLAMA_HOST", "127.0.0.1:11434")
    providers = _providers_from_env()
    by_name = {p.name: p for p in providers}
    assert by_name["lm-studio"].model == "local-model-x"
    assert by_name["lm-studio"].base_url == "http://127.0.0.1:1234/v1"
    assert by_name["ollama"].base_url == "http://127.0.0.1:11434/v1"
    _ = _json  # silence unused import lint in case of strict runs
