"""Wire-format adapters for LLM providers.

One pure-function set per *shape* of API (OpenAI-compatible, Anthropic,
Gemini, Cohere, Azure OpenAI). ``llm.py`` owns transport, retries and
failover; this module owns payload/request translation and response
parsing so each shape is unit-testable with recorded fixtures.
"""
from __future__ import annotations

import os
from typing import Any
from urllib.parse import quote

KINDS = {"openai", "anthropic", "gemini", "cohere", "azure"}

_ALIASES = {
    "openai-compatible": "openai",
    "openai_compatible": "openai",
    "compat": "openai",
    "claude": "anthropic",
    "google": "gemini",
    "google-gemini": "gemini",
    "azure-openai": "azure",
    "azure_openai": "azure",
}


def normalize_kind(raw: str | None) -> str:
    kind = (raw or "openai").strip().lower()
    kind = _ALIASES.get(kind, kind)
    return kind if kind in KINDS else "openai"


def resolve_api_key(config) -> str:
    """Inline key wins; otherwise look up the env var named by api_key_env."""
    if getattr(config, "api_key", ""):
        return config.api_key
    env_name = getattr(config, "api_key_env", "") or ""
    return os.environ.get(env_name, "") if env_name else ""


def headers_for(config) -> dict[str, str]:
    kind = normalize_kind(getattr(config, "kind", "openai"))
    key = resolve_api_key(config)
    headers: dict[str, str] = {"Content-Type": "application/json"}
    if kind == "anthropic":
        if key:
            headers["x-api-key"] = key
        headers["anthropic-version"] = "2023-06-01"
    elif kind == "gemini":
        if key:
            headers["x-goog-api-key"] = key
    elif kind == "azure":
        if key:
            headers["api-key"] = key
    elif key:
        headers["Authorization"] = f"Bearer {key}"
    # Per-provider extra headers (e.g. OpenRouter attribution).
    for name, value in (getattr(config, "extra_headers", {}) or {}).items():
        headers[str(name)] = str(value)
    return headers


def endpoint_url(config, model: str) -> str:
    kind = normalize_kind(getattr(config, "kind", "openai"))
    base = (getattr(config, "base_url", "") or "").rstrip("/")
    if kind == "anthropic":
        if base.endswith("/v1/messages") or base.endswith("/messages"):
            return base
        return f"{base}/v1/messages" if not base.endswith("/v1") else f"{base}/messages"
    if kind == "gemini":
        version = "v1beta"
        return f"{base}/{version}/models/{quote(model, safe='')}:generateContent"
    if kind == "cohere":
        if base.endswith("/v2/chat"):
            return base
        root = base[: -len("/v1")] if base.endswith("/v1") else base
        return f"{root}/v2/chat"
    if kind == "azure":
        version = getattr(config, "azure_api_version", "") or "2024-10-21"
        return f"{base}/openai/deployments/{quote(model, safe='')}/chat/completions?api-version={version}"
    if base.endswith("/chat/completions"):
        return base
    return f"{base}/chat/completions"


def _split_system(messages: list[dict]) -> tuple[str, list[dict]]:
    system = "\n\n".join(m.get("content", "") for m in messages if m.get("role") == "system")
    rest = [m for m in messages if m.get("role") != "system"]
    return system.strip(), rest


def build_payload(
    config, model: str, messages: list[dict],
    temperature: float, max_tokens: int, json_mode: bool,
) -> dict[str, Any]:
    kind = normalize_kind(getattr(config, "kind", "openai"))
    if kind == "anthropic":
        system, rest = _split_system(messages)
        payload: dict[str, Any] = {
            "model": model,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "messages": [{"role": m.get("role", "user"), "content": m.get("content", "")} for m in rest],
        }
        if system:
            payload["system"] = system
        return payload
    if kind == "gemini":
        system, rest = _split_system(messages)
        role_map = {"assistant": "model", "model": "model"}
        contents = [
            {
                "role": role_map.get(m.get("role", "user"), "user"),
                "parts": [{"text": m.get("content", "")}],
            }
            for m in rest
        ]
        gen: dict[str, Any] = {
            "temperature": temperature,
            "maxOutputTokens": max_tokens,
            "candidateCount": 1,
        }
        if json_mode:
            gen["responseMimeType"] = "application/json"
        payload = {
            "contents": contents,
            "generationConfig": gen,
            "safetySettings": [
                {"category": category, "threshold": "BLOCK_NONE"}
                for category in (
                    "HARM_CATEGORY_HATE_SPEECH",
                    "HARM_CATEGORY_DANGEROUS_CONTENT",
                    "HARM_CATEGORY_SEXUALLY_EXPLICIT",
                    "HARM_CATEGORY_HARASSMENT",
                )
            ],
        }
        if system:
            payload["systemInstruction"] = {"parts": [{"text": system}]}
        return payload
    if kind == "cohere":
        return {
            "model": model,
            "messages": [{"role": m.get("role", "user"), "content": m.get("content", "")} for m in messages],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
    payload = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    if json_mode and kind == "openai":
        payload["response_format"] = {"type": "json_object"}
    return payload


def _openai_text(body: dict) -> str:
    choice = (body.get("choices") or [{}])[0]
    content = (choice.get("message") or {}).get("content")
    if isinstance(content, list):
        return "".join(
            part.get("text", "") for part in content
            if isinstance(part, dict) and part.get("type") in (None, "text", "output_text")
        )
    return content or ""


def extract_text(config, body: dict) -> str:
    kind = normalize_kind(getattr(config, "kind", "openai"))
    if kind == "anthropic":
        parts = []
        for block in body.get("content") or []:
            if isinstance(block, dict) and block.get("type") == "text":
                parts.append(block.get("text", ""))
        return "".join(parts)
    if kind == "gemini":
        feedback = body.get("promptFeedback") or {}
        if feedback.get("blockReason"):
            raise ValueError(f"gemini blocked prompt: {feedback['blockReason']}")
        candidates = body.get("candidates") or []
        if not candidates:
            raise ValueError("gemini returned no candidates")
        parts = ((candidates[0].get("content") or {}).get("parts") or [])
        return "".join(p.get("text", "") for p in parts if isinstance(p, dict))
    if kind == "cohere":
        message = body.get("message") or {}
        content = message.get("content")
        if isinstance(content, list):
            return "".join(
                c.get("text", "") for c in content
                if isinstance(c, dict) and c.get("type") in (None, "text")
            )
        if isinstance(content, str):
            return content
        return _openai_text(body)
    return _openai_text(body)


def extract_usage(config, body: dict) -> tuple[int, int]:
    kind = normalize_kind(getattr(config, "kind", "openai"))
    usage = body.get("usage") or body.get("usageMetadata") or {}
    if kind == "gemini":
        return (
            int(usage.get("promptTokenCount") or 0),
            int(usage.get("candidatesTokenCount") or 0),
        )
    if kind == "cohere":
        billed = usage.get("billed_units") or {}
        return (
            int(usage.get("input_tokens") or billed.get("input_tokens") or billed.get("input") or 0),
            int(usage.get("output_tokens") or billed.get("output_tokens") or billed.get("output") or 0),
        )
    return (
        int(usage.get("prompt_tokens") or usage.get("input_tokens") or 0),
        int(usage.get("completion_tokens") or usage.get("output_tokens") or 0),
    )


def models_url(config) -> str | None:
    kind = normalize_kind(getattr(config, "kind", "openai"))
    base = (getattr(config, "base_url", "") or "").rstrip("/")
    if kind == "anthropic":
        return f"{base}/models" if base.endswith("/v1") else f"{base}/v1/models"
    if kind == "gemini":
        return f"{base}/v1beta/models"
    if kind == "cohere":
        root = base[: -len("/v1")] if base.endswith("/v1") else base
        return f"{root}/v2/models"
    if kind == "azure":
        return None  # deployment-listing needs a data-plane scope; skip discovery
    if base.endswith("/chat/completions"):
        base = base[: -len("/chat/completions")]
    return f"{base}/models"


def parse_models(config, body: dict) -> list[str]:
    kind = normalize_kind(getattr(config, "kind", "openai"))
    if kind == "gemini":
        names = []
        for item in body.get("models") or []:
            methods = item.get("supportedGenerationMethods") or []
            if methods and "generateContent" not in methods:
                continue
            name = (item.get("name") or "").removeprefix("models/")
            if name:
                names.append(name)
        return names
    if kind == "cohere":
        return [m.get("name") for m in (body.get("models") or []) if isinstance(m, dict) and m.get("name")]
    return [
        item.get("id") for item in (body.get("data") or [])
        if isinstance(item, dict) and item.get("id")
    ]
