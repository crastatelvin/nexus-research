"""LLM routing with failover, JSON repair, circuit breaking and accounting.

Wire formats live in ``providers.py`` (OpenAI-compatible, Anthropic, Gemini,
Cohere, Azure). The OpenAI-compatible shape alone covers Groq, OpenRouter,
Together, Cerebras, vLLM, Ollama, LM Studio and the local gemini-web2api
proxy; the native adapters cover the rest.

Reliability is layered:

1. provider order + circuit breaker
2. retry with exponential backoff on 429/5xx/timeout
3. ``response_format`` downgrade when a proxy rejects JSON mode
4. tolerant JSON extraction (fences, prose wrappers, trailing commas)
5. one repair turn that shows the model its own validation error
"""
from __future__ import annotations

import asyncio
import contextvars
import hashlib
import json
import logging
import random
import re
import time
from dataclasses import dataclass, field
from typing import Any, TypeVar
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, ValidationError

from .config import ProviderConfig, Settings
from .events import EventBus
from .providers import (
    build_payload,
    endpoint_url,
    extract_text,
    extract_usage,
    headers_for,
    models_url,
    normalize_kind,
    parse_models,
)

logger = logging.getLogger("nexus.llm")

SchemaT = TypeVar("SchemaT", bound=BaseModel)

# Set by the orchestrator for the duration of a run; generate_json() picks the
# caller's BYOK providers up from here (asyncio tasks copy the context).
CURRENT_USER: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "nexus_current_user", default=None,
)


class _ProbeModel(BaseModel):
    ok: bool = True
    message: str = ""


class LLMError(RuntimeError):
    """Base error for LLM interaction."""


class NoProviderError(LLMError):
    """No provider is configured (or all are circuit-broken)."""


class BudgetExceededError(LLMError):
    """The run's token budget cannot accommodate another call."""


# --------------------------------------------------------------------------- #
# token accounting
# --------------------------------------------------------------------------- #
@dataclass
class Ledger:
    tokens_in: int = 0
    tokens_out: int = 0
    calls: int = 0
    failures: int = 0
    cache_hits: int = 0

    @property
    def total(self) -> int:
        return self.tokens_in + self.tokens_out


class TokenLedger:
    def __init__(self) -> None:
        self._runs: dict[str, Ledger] = {}

    def get(self, run_id: str) -> Ledger:
        return self._runs.setdefault(run_id, Ledger())

    def charge(self, run_id: str, tokens_in: int, tokens_out: int) -> Ledger:
        ledger = self.get(run_id)
        ledger.tokens_in += max(0, tokens_in)
        ledger.tokens_out += max(0, tokens_out)
        ledger.calls += 1
        return ledger

    def drop(self, run_id: str) -> None:
        self._runs.pop(run_id, None)


# --------------------------------------------------------------------------- #
# circuit breaker
# --------------------------------------------------------------------------- #
@dataclass
class Breaker:
    failures: int = 0
    opened_at: float = 0.0

    def available(self, cooldown: float = 45.0) -> bool:
        if self.failures < 3:
            return True
        return (time.monotonic() - self.opened_at) > cooldown

    def fail(self) -> None:
        self.failures += 1
        if self.failures >= 3:
            self.opened_at = time.monotonic()

    def reset(self) -> None:
        self.failures = 0
        self.opened_at = 0.0


# --------------------------------------------------------------------------- #
# schema → example skeleton
# --------------------------------------------------------------------------- #
def _example_for(annotation: Any, depth: int = 0) -> Any:
    if depth > 6:
        return None
    origin = getattr(annotation, "__origin__", None)
    if origin is list:
        args = getattr(annotation, "__args__", ())
        return [_example_for(args[0], depth + 1)] if args else []
    if origin is dict:
        return {}
    if origin in (tuple, set):
        return []
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        return {
            name: _example_for(field.annotation, depth + 1)
            for name, field in annotation.model_fields.items()
        }
    if str(annotation).startswith("typing.Literal"):
        args = getattr(annotation, "__args__", ())
        return args[0] if args else "value"
    if annotation is str:
        return "…"
    if annotation is int:
        return 0
    if annotation is float:
        return 0.0
    if annotation is bool:
        return True
    return None


def schema_example(schema: type[BaseModel]) -> str:
    return json.dumps(_example_for(schema), ensure_ascii=False, indent=None)


# --------------------------------------------------------------------------- #
# tolerant JSON extraction
# --------------------------------------------------------------------------- #
_FENCE = re.compile(r"```(?:json|JSON)?\s*(.*?)\s*```", re.S)


def _balanced_object(text: str) -> str | None:
    start = text.find("{")
    if start == -1:
        return None
    depth = 0
    in_string = False
    escaped = False
    for index in range(start, len(text)):
        char = text[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return text[start:index + 1]
    return None


def extract_json(text: str) -> dict[str, Any]:
    if not text or not text.strip():
        raise LLMError("Empty completion.")

    candidates: list[str] = []
    stripped = text.strip()
    candidates.append(stripped)

    fence = _FENCE.search(stripped)
    if fence:
        candidates.insert(0, fence.group(1).strip())

    balanced = _balanced_object(stripped)
    if balanced:
        candidates.append(balanced)

    for candidate in candidates:
        for attempt in (candidate, candidate.replace(",}", "}").replace(",]", "]"),
                        candidate.replace("“", '"').replace("”", '"').replace("’", "'")):
            try:
                parsed = json.loads(attempt)
                if isinstance(parsed, dict):
                    return parsed
                if isinstance(parsed, list):
                    return {"findings": parsed}
            except json.JSONDecodeError:
                continue

    raise LLMError(f"Could not parse JSON from completion: {stripped[:160]!r}")


# --------------------------------------------------------------------------- #
# router
# --------------------------------------------------------------------------- #
@dataclass
class ProviderState:
    config: ProviderConfig
    client: httpx.AsyncClient
    semaphore: asyncio.Semaphore
    breaker: Breaker = field(default_factory=Breaker)
    healthy: bool = True
    calls: int = 0
    errors: int = 0
    tokens_in: int = 0
    tokens_out: int = 0

    @property
    def name(self) -> str:
        return self.config.name


LOCAL_CANDIDATES = (
    ("ollama", "http://127.0.0.1:11434/v1"),
    ("lm-studio", "http://127.0.0.1:1234/v1"),
    ("vllm", "http://127.0.0.1:8000/v1"),
    ("llama.cpp", "http://127.0.0.1:8080/v1"),
)


async def discover_local_providers(settings: Settings, client: httpx.AsyncClient) -> list[ProviderConfig]:
    """Probe well-known local runtimes; register whatever answers /models.

    Names/bases already configured explicitly always win. Discovery is
    best-effort and time-boxed so a silent port never stalls boot.
    """
    existing_names = {p.name for p in settings.providers}
    existing_bases = {p.base_url.rstrip("/") for p in settings.providers}
    candidates = [
        (name, base) for name, base in LOCAL_CANDIDATES
        if name not in existing_names and base.rstrip("/") not in existing_bases
    ]
    if not candidates:
        return []

    async def _probe(name: str, base: str):
        try:
            response = await client.get(f"{base}/models", timeout=1.2)
            if response.status_code >= 400:
                return None
            models = parse_models(
                ProviderConfig(name=name, base_url=base, model="x"), response.json(),
            )
        except Exception:  # noqa: BLE001 - closed port is the common case
            return None
        if not models:
            return None
        return ProviderConfig(
            name=name, base_url=base, api_key="local", kind="openai",
            model=models[0], timeout=180.0, json_mode=False,
            priority=40 + len(LOCAL_CANDIDATES),
        )

    found = await asyncio.gather(*(_probe(name, base) for name, base in candidates))
    return [item for item in found if item is not None]


class LLMRouter:
    def __init__(self, settings: Settings, client: httpx.AsyncClient, bus: EventBus | None = None,
                 store=None):
        self.settings = settings
        self.bus = bus
        self.store = store
        self.ledger = TokenLedger()
        self._client = client
        self._user_cache: dict[str, tuple[str, list[ProviderState]]] = {}
        self._secret: str | None = None
        self._states = [
            ProviderState(
                config=cfg,
                client=client,
                semaphore=asyncio.Semaphore(max(1, cfg.max_concurrency)),
            )
            for cfg in settings.providers
        ]

    @property
    def available(self) -> bool:
        return any(state.healthy and state.breaker.available() for state in self._states)

    async def probe(self) -> None:
        """Mark unreachable providers as down so `auto` mode degrades to demo.

        Local providers get a short timeout (they should answer instantly);
        remote providers are probed via their models endpoint and flipped
        unhealthy only on hard failures.
        """
        for state in self._states:
            local = _is_local_url(state.config.base_url)
            url = models_url(state.config)
            if url is None:
                continue  # azure: no discovery endpoint; trust config
            try:
                response = await state.client.get(
                    url, headers=_headers(state.config),
                    timeout=2.0 if local else 4.0,
                )
                if response.status_code >= 400:
                    raise LLMError(f"HTTP {response.status_code}")
                state.breaker.reset()
                state.healthy = True
                logger.info("provider %s reachable (%s)", state.name, state.config.base_url)
            except Exception as exc:  # noqa: BLE001
                state.healthy = False
                for _ in range(3):
                    state.breaker.fail()
                logger.warning("provider %s unreachable (%s); auto mode will use demo",
                               state.name, exc)

    def _state(self, name: str) -> "ProviderState | None":
        for state in self._states:
            if state.name == name:
                return state
        return None

    async def list_models(self, name: str) -> tuple[list[str], str]:
        """Best-effort model discovery for one provider. Returns (models, error)."""
        state = self._state(name)
        if state is None:
            return [], f"unknown provider {name!r}"
        url = models_url(state.config)
        if url is None:
            return [], "model discovery not supported for this provider kind"
        try:
            response = await state.client.get(url, headers=_headers(state.config), timeout=10.0)
        except Exception as exc:  # noqa: BLE001
            return [], _short(f"{type(exc).__name__}: {exc}")
        if response.status_code >= 400:
            return [], f"HTTP {response.status_code}"
        try:
            return parse_models(state.config, response.json()), ""
        except ValueError as exc:
            return [], _short(exc)

    async def test_provider(self, name: str) -> dict[str, Any]:
        """Probe one provider end-to-end: models + a tiny JSON generation."""
        state = self._state(name)
        if state is None:
            return {"name": name, "ok": False, "error": f"unknown provider {name!r}"}
        result: dict[str, Any] = {
            "name": state.name,
            "kind": normalize_kind(state.config.kind),
            "model": state.config.model_for("scout"),
            "base_url": state.config.base_url,
            "ok": False,
        }
        started = time.monotonic()
        models, models_error = await self.list_models(name)
        result["models_count"] = len(models)
        result["models_sample"] = models[:8]
        result["models_error"] = models_error or None
        result["models_latency_ms"] = int((time.monotonic() - started) * 1000)

        messages = self._messages(_ProbeModel, "Say ok.", "You are a connectivity probe.")
        started = time.monotonic()
        try:
            parsed, _usage = await self._call_provider(
                state, _ProbeModel, messages, "probe", 0.0, 48, None, None,
            )
        except Exception as exc:  # noqa: BLE001
            result["error"] = _short(f"{type(exc).__name__}: {exc}", 300)
            if "401" in result["error"] or "403" in result["error"]:
                result["error"] += " (check the API key)"
            result["test_latency_ms"] = int((time.monotonic() - started) * 1000)
            return result
        result["test"] = {
            "ok": True,
            "message": parsed.message,
            "latency_ms": int((time.monotonic() - started) * 1000),
        }
        result["ok"] = True
        result["error"] = None
        return result

    def status(self) -> list[dict[str, Any]]:
        return [
            {
                "name": state.name,
                "kind": normalize_kind(state.config.kind),
                "model": state.config.model,
                "models": state.config.models,
                "base_url": state.config.base_url,
                "local": _is_local_url(state.config.base_url),
                "available": state.healthy and state.breaker.available(),
                "healthy": state.healthy,
                "calls": state.calls,
                "errors": state.errors,
                "tokens_in": state.tokens_in,
                "tokens_out": state.tokens_out,
            }
            for state in self._states
        ]

    # -- per-user (BYOK) provider states ------------------------------------ #
    def invalidate_user(self, user_id: str) -> None:
        self._user_cache.pop(user_id, None)

    async def user_provider_count(self, user_id: str | None) -> int:
        if not user_id or not self.store:
            return 0
        try:
            return len(await self.store.list_user_providers(user_id))
        except Exception:  # noqa: BLE001
            return 0

    async def _states_for(self, user_id: str | None) -> list[ProviderState]:
        if not user_id or not self.store:
            return self._states
        try:
            rows = await self.store.list_user_providers(user_id)
        except Exception:  # noqa: BLE001 - BYOK must never break global routing
            return self._states
        rows = [r for r in rows if r.get("enabled", 1)]
        if not rows:
            return self._states
        fingerprint = "|".join(f"{r['id']}:{r.get('updated_at', '')}" for r in rows)
        cached = self._user_cache.get(user_id)
        if cached and cached[0] == fingerprint:
            return cached[1]
        from .auth import decrypt_secret, resolve_secret_key
        if self._secret is None:
            self._secret = resolve_secret_key(self.settings)
        states: list[ProviderState] = []
        for row in rows:
            try:
                key = decrypt_secret(row["api_key_enc"], self._secret) if row.get("api_key_enc") else ""
            except Exception:  # noqa: BLE001 - corrupted/undecryptable row: skip it
                continue
            try:
                models = json.loads(row.get("models_json") or "{}")
            except ValueError:
                models = {}
            cfg = ProviderConfig(
                name=row["name"], base_url=row["base_url"], api_key=key,
                kind=row.get("kind") or "openai", model=row.get("model") or "",
                models={str(k): str(v) for k, v in (models or {}).items()},
                timeout=120.0, priority=int(row.get("priority") or 10),
            )
            if not cfg.configured:
                continue
            states.append(ProviderState(
                config=cfg, client=self._client,
                semaphore=asyncio.Semaphore(max(1, cfg.max_concurrency)),
            ))
        merged = [*states, *self._states]
        self._user_cache[user_id] = (fingerprint, merged)
        return merged

    # -- public API -------------------------------------------------------- #
    async def generate_json(
        self,
        *,
        schema: type[SchemaT],
        prompt: str,
        system: str = "",
        agent: str = "NEXUS",
        run_id: str | None = None,
        temperature: float | None = None,
        max_tokens: int = 900,
        model: str | None = None,
        cache_ttl: int = 0,
        budget: int | None = None,
    ) -> SchemaT:
        states = await self._states_for(CURRENT_USER.get())
        if not states:
            raise NoProviderError("No LLM provider configured.")

        temperature = self.settings.llm_temperature if temperature is None else temperature
        cache_key = None
        if cache_ttl > 0 and temperature <= 0.35:
            digest = hashlib.sha256(
                f"{schema.__name__}|{model}|{temperature}|{system}|{prompt}|{CURRENT_USER.get() or ''}".encode()
            ).hexdigest()
            cache_key = f"llm:{digest}"
            cached = await self.store.cache_get(cache_key) if self.store else None
            if isinstance(cached, dict):
                try:
                    if run_id:
                        self.ledger.get(run_id).cache_hits += 1
                    return schema.model_validate(cached)
                except ValidationError:
                    pass

        if run_id and budget is not None:
            estimated = self.estimate_tokens(prompt) + self.estimate_tokens(system) + max_tokens
            if self.ledger.get(run_id).total + estimated > budget:
                raise BudgetExceededError(
                    f"Token budget reached at {agent} "
                    f"({self.ledger.get(run_id).total}/{budget})."
                )

        messages = self._messages(schema, prompt, system)
        last_error: Exception | None = None

        for state in states:
            if not (state.healthy and state.breaker.available()):
                continue
            try:
                parsed, raw_usage = await self._call_provider(
                    state, schema, messages, agent, temperature, max_tokens, model, run_id,
                )
                if cache_key and self.store:
                    await self.store.cache_set(cache_key, parsed.model_dump(), cache_ttl)
                return parsed
            except BudgetExceededError:
                raise
            except Exception as exc:  # noqa: BLE001 - provider failures are expected
                last_error = exc
                state.errors += 1
                state.breaker.fail()
                if run_id:
                    self.ledger.get(run_id).failures += 1
                logger.warning("[%s] provider %s failed: %s", run_id, state.name, exc)
                await self._emit(run_id, agent, "llm_fallback",
                                 f"{state.name} unavailable: {_short(exc)}",
                                 {"provider": state.name, "error": _short(exc)})

        if last_error is not None:
            raise LLMError(f"All providers failed. Last error: {last_error}") from last_error
        raise NoProviderError("Every provider is circuit-broken. Try again shortly.")

    # -- internals --------------------------------------------------------- #
    def _messages(self, schema: type[BaseModel], prompt: str, system: str) -> list[dict]:
        example = schema_example(schema)
        guard = (
            "Reply with a single JSON object and nothing else. "
            "No markdown fences, no commentary. "
            f"The object must match this shape exactly:\n{example}"
        )
        system_text = f"{system.strip()}\n\n{guard}" if system else guard
        return [
            {"role": "system", "content": system_text},
            {"role": "user", "content": prompt},
        ]

    async def _call_provider(
        self,
        state: ProviderState,
        schema: type[SchemaT],
        messages: list[dict],
        agent: str,
        temperature: float,
        max_tokens: int,
        model: str | None,
        run_id: str | None,
    ) -> tuple[SchemaT, dict]:
        chosen_model = model or state.config.model_for(agent)
        attempts = self.settings.llm_retries + 1
        json_mode = state.config.json_mode
        last_exc: Exception | None = None

        for attempt in range(attempts):
            started = time.monotonic()
            payload = build_payload(
                state.config, chosen_model, messages, temperature, max_tokens, json_mode,
            )

            try:
                async with state.semaphore:
                    response = await state.client.post(
                        endpoint_url(state.config, chosen_model),
                        json=payload,
                        headers=_headers(state.config),
                        timeout=state.config.timeout,
                    )
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_exc = exc
                await asyncio.sleep(_backoff(attempt))
                continue

            if response.status_code == 400 and json_mode:
                json_mode = False
                continue
            if response.status_code in (401, 403):
                raise LLMError(f"{state.name} rejected credentials ({response.status_code}).")
            if response.status_code == 429 or response.status_code >= 500:
                last_exc = LLMError(f"{state.name} HTTP {response.status_code}")
                await asyncio.sleep(_backoff(attempt))
                continue
            if response.status_code >= 400:
                raise LLMError(
                    f"{state.name} HTTP {response.status_code}: {response.text[:200]}"
                )

            try:
                body = response.json()
            except ValueError as exc:
                last_exc = exc
                continue

            try:
                content = extract_text(state.config, body)
            except ValueError as exc:
                last_exc = exc
                continue
            tokens_in, tokens_out = extract_usage(state.config, body)
            if not tokens_in:
                tokens_in = self.estimate_tokens(json.dumps(messages, ensure_ascii=False))
            if not tokens_out:
                tokens_out = self.estimate_tokens(content)
            usage = body.get("usage") or {}

            try:
                parsed = schema.model_validate(extract_json(content))
            except (LLMError, ValidationError) as exc:
                repaired = await self._repair(
                    state, schema, messages, content, exc, chosen_model, temperature,
                    max_tokens, run_id, agent,
                )
                if repaired is None:
                    last_exc = exc
                    continue
                parsed, tokens_in, tokens_out = repaired

            state.calls += 1
            state.tokens_in += tokens_in
            state.tokens_out += tokens_out
            state.breaker.reset()
            state.healthy = True
            if run_id:
                self.ledger.charge(run_id, tokens_in, tokens_out)
            latency = int((time.monotonic() - started) * 1000)
            await self._emit(run_id, agent, "llm_call", f"{chosen_model} · {tokens_in + tokens_out} tok",
                             {"provider": state.name, "model": chosen_model,
                              "tokens_in": tokens_in, "tokens_out": tokens_out,
                              "latency_ms": latency})
            return parsed, usage

        raise LLMError(f"{state.name} failed after {attempts} attempts: {last_exc}")

    async def _repair(
        self,
        state: ProviderState,
        schema: type[SchemaT],
        messages: list[dict],
        broken: str,
        error: Exception,
        model: str,
        temperature: float,
        max_tokens: int,
        run_id: str | None,
        agent: str,
    ) -> tuple[SchemaT, int, int] | None:
        """One corrective turn: show the model its own output plus the validator error."""
        repair_messages = messages + [
            {"role": "assistant", "content": broken[:4000]},
            {"role": "user", "content": (
                f"That output failed validation: {_short(error, 300)}\n"
                f"Return the corrected JSON object only, matching this shape: "
                f"{schema_example(schema)}"
            )},
        ]
        try:
            async with state.semaphore:
                response = await state.client.post(
                    endpoint_url(state.config, model),
                    json=build_payload(
                        state.config, model, repair_messages, 0,
                        min(max_tokens * 2, 2400), False,
                    ),
                    headers=_headers(state.config),
                    timeout=state.config.timeout,
                )
            if response.status_code >= 400:
                return None
            body = response.json()
            content = extract_text(state.config, body)
            parsed = schema.model_validate(extract_json(content))
            tokens_in, tokens_out = extract_usage(state.config, body)
            if not tokens_in:
                tokens_in = self.estimate_tokens(json.dumps(repair_messages, ensure_ascii=False))
            if not tokens_out:
                tokens_out = self.estimate_tokens(content)
            await self._emit(run_id, agent, "llm_repair", "Schema repair succeeded.",
                             {"model": model})
            return parsed, tokens_in, tokens_out
        except Exception as exc:  # noqa: BLE001
            logger.debug("repair failed: %s", exc)
            return None

    async def _emit(self, run_id: str | None, agent: str, type: str, message: str,
                    data: dict) -> None:
        if not run_id or not self.bus:
            return
        try:
            await self.bus.publish(run_id, type=type, agent=agent, status="info",
                                   message=message, data=data)
        except Exception:  # noqa: BLE001 - telemetry must never break a run
            pass

    @staticmethod
    def estimate_tokens(text: str) -> int:
        return max(1, len(text) // 4)


def _headers(config: ProviderConfig) -> dict[str, str]:
    return headers_for(config)


def _completions_url(base_url: str) -> str:
    base = base_url.rstrip("/")
    if base.endswith("/chat/completions"):
        return base
    return f"{base}/chat/completions"


def _is_local_url(url: str) -> bool:
    host = (urlsplit(url).hostname or "").lower()
    return host in {"localhost", "127.0.0.1", "::1", "0.0.0.0"} or host.endswith(".local")


def _backoff(attempt: int) -> float:
    return min(8.0, (0.7 * (2 ** attempt))) + random.random() * 0.3


def _short(exc: Exception | str, limit: int = 180) -> str:
    text = str(exc).replace("\n", " ")
    return text[:limit]
