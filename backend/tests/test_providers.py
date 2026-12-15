"""Provider wire-format adapter tests (recorded-shape fixtures, no network)."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from nexus.config import ProviderConfig
from nexus.providers import (
    build_payload,
    endpoint_url,
    extract_text,
    extract_usage,
    headers_for,
    models_url,
    normalize_kind,
    parse_models,
)


def cfg(kind: str, **kw) -> ProviderConfig:
    base = {
        "openai": "https://api.openai.com/v1",
        "anthropic": "https://api.anthropic.com",
        "gemini": "https://generativelanguage.googleapis.com",
        "cohere": "https://api.cohere.com",
        "azure": "https://res.openai.azure.com",
    }[kind]
    return ProviderConfig(name=kind, base_url=base, api_key="test-key", kind=kind,
                          model=kw.pop("model", "m1"), **kw)


MESSAGES = [
    {"role": "system", "content": "SYS"},
    {"role": "user", "content": "USER"},
]


@pytest.mark.parametrize("kind,url", [
    ("openai", "https://api.openai.com/v1/chat/completions"),
    ("anthropic", "https://api.anthropic.com/v1/messages"),
    ("gemini", "https://generativelanguage.googleapis.com/v1beta/models/m1:generateContent"),
    ("cohere", "https://api.cohere.com/v2/chat"),
    ("azure", "https://res.openai.azure.com/openai/deployments/m1/chat/completions?api-version=2024-10-21"),
])
def test_endpoint_url_per_kind(kind, url):
    assert endpoint_url(cfg(kind), "m1") == url


def test_headers_per_kind():
    assert headers_for(cfg("openai"))["Authorization"] == "Bearer test-key"
    anth = headers_for(cfg("anthropic"))
    assert anth["x-api-key"] == "test-key"
    assert anth["anthropic-version"] == "2023-06-01"
    assert headers_for(cfg("gemini"))["x-goog-api-key"] == "test-key"
    assert headers_for(cfg("azure"))["api-key"] == "test-key"
    assert headers_for(cfg("cohere"))["Authorization"] == "Bearer test-key"


def test_payload_shapes():
    anth = build_payload(cfg("anthropic"), "m1", MESSAGES, 0.2, 100, True)
    assert anth["system"] == "SYS"
    assert anth["messages"] == [{"role": "user", "content": "USER"}]
    assert anth["max_tokens"] == 100

    gem = build_payload(cfg("gemini"), "m1", MESSAGES, 0.2, 100, True)
    assert gem["generationConfig"]["responseMimeType"] == "application/json"
    assert gem["systemInstruction"]["parts"][0]["text"] == "SYS"
    assert gem["contents"][0]["role"] == "user"

    oai = build_payload(cfg("openai"), "m1", MESSAGES, 0.2, 100, True)
    assert oai["response_format"] == {"type": "json_object"}
    oai_off = build_payload(cfg("openai"), "m1", MESSAGES, 0.2, 100, False)
    assert "response_format" not in oai_off


def test_extract_text_per_kind():
    assert extract_text(cfg("openai"), {"choices": [{"message": {"content": "hi"}}]}) == "hi"
    assert extract_text(cfg("anthropic"), {"content": [
        {"type": "text", "text": "a"}, {"type": "tool_use", "text": "x"},
        {"type": "text", "text": "b"}]}) == "ab"
    assert extract_text(cfg("gemini"), {"candidates": [
        {"content": {"parts": [{"text": "g1"}, {"text": "g2"}]}}]}) == "g1g2"
    assert extract_text(cfg("cohere"), {"message": {"content": [
        {"type": "text", "text": "c"}]}}) == "c"
    with pytest.raises(ValueError):
        extract_text(cfg("gemini"), {"promptFeedback": {"blockReason": "SAFETY"}})


def test_extract_usage_per_kind():
    assert extract_usage(cfg("anthropic"), {"usage": {"input_tokens": 3, "output_tokens": 4}}) == (3, 4)
    assert extract_usage(cfg("gemini"), {"usageMetadata": {
        "promptTokenCount": 5, "candidatesTokenCount": 6}}) == (5, 6)
    assert extract_usage(cfg("openai"), {"usage": {
        "prompt_tokens": 7, "completion_tokens": 8}}) == (7, 8)


def test_models_url_and_parse():
    assert models_url(cfg("azure")) is None
    assert parse_models(cfg("openai"), {"data": [{"id": "a"}, {"id": "b"}]}) == ["a", "b"]
    assert parse_models(cfg("gemini"), {"models": [
        {"name": "models/gemini-x", "supportedGenerationMethods": ["generateContent"]},
        {"name": "models/embed", "supportedGenerationMethods": ["embedContent"]},
    ]}) == ["gemini-x"]


def test_normalize_kind_aliases():
    assert normalize_kind("claude") == "anthropic"
    assert normalize_kind("google") == "gemini"
    assert normalize_kind("openai-compatible") == "openai"
    assert normalize_kind(None) == "openai"
    assert normalize_kind("nonsense") == "openai"


def test_api_key_env_resolution(monkeypatch):
    monkeypatch.setenv("MY_PROVIDER_KEY", "secret-from-env")
    config = ProviderConfig(name="x", base_url="https://api.openai.com/v1",
                            api_key_env="MY_PROVIDER_KEY", model="m")
    assert headers_for(config)["Authorization"] == "Bearer secret-from-env"
    # duck-typed configs still work (providers module never imports config)
    ns = SimpleNamespace(kind="openai", api_key="k", api_key_env="", extra_headers={}, base_url="https://x")
    assert len(build_payload(ns, "m", MESSAGES, 0.1, 10, True)["messages"]) == 2
