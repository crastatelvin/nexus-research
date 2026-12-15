"""Configuration for NEXUS v3.

Everything is environment-driven and validated at startup. No hidden globals:
one Settings object is created in the app factory and injected downward.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover - optional
    def load_dotenv(*_args, **_kwargs):
        return False


# --------------------------------------------------------------------------- #
# env helpers
# --------------------------------------------------------------------------- #
def _str(name: str, default: str = "") -> str:
    return (os.getenv(name) or default).strip()


def _int(name: str, default: int) -> int:
    try:
        return int(_str(name, str(default)))
    except ValueError:
        return default


def _float(name: str, default: float) -> float:
    try:
        return float(_str(name, str(default)))
    except ValueError:
        return default


def _bool(name: str, default: bool) -> bool:
    raw = _str(name, "").lower()
    if not raw:
        return default
    return raw in {"1", "true", "yes", "on"}


def _list(name: str, default: list[str] | None = None) -> list[str]:
    raw = _str(name, "")
    if not raw:
        return list(default or [])
    return [part.strip() for part in raw.split(",") if part.strip()]


def _json(name: str, default):
    raw = _str(name, "")
    if not raw:
        return default
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return default


# --------------------------------------------------------------------------- #
# depth profiles
# --------------------------------------------------------------------------- #
@dataclass(frozen=True, slots=True)
class DepthProfile:
    name: str
    queries: int
    sources: int
    passages_per_source: int
    findings: int
    token_budget: int
    deadline_seconds: int
    per_engine: int
    min_domains: int


DEPTH_PROFILES: dict[str, DepthProfile] = {
    "quick": DepthProfile("quick", queries=2, sources=4, passages_per_source=3, findings=6,
                          token_budget=9_000, deadline_seconds=90, per_engine=4, min_domains=2),
    "standard": DepthProfile("standard", queries=4, sources=8, passages_per_source=5, findings=11,
                             token_budget=28_000, deadline_seconds=180, per_engine=6, min_domains=3),
    "deep": DepthProfile("deep", queries=6, sources=14, passages_per_source=7, findings=18,
                         token_budget=64_000, deadline_seconds=360, per_engine=8, min_domains=5),
    "exhaustive": DepthProfile("exhaustive", queries=9, sources=22, passages_per_source=9, findings=26,
                               token_budget=130_000, deadline_seconds=600, per_engine=10, min_domains=7),
}


# --------------------------------------------------------------------------- #
# providers
# --------------------------------------------------------------------------- #
@dataclass(slots=True)
class ProviderConfig:
    """An LLM endpoint. ``kind`` selects the wire-format adapter.

    Kinds: ``openai`` (OpenAI-compatible incl. Groq/OpenRouter/Ollama/
    proxies), ``anthropic``, ``gemini``, ``cohere``, ``azure``.
    """

    name: str = "local"
    base_url: str = ""
    api_key: str = ""
    api_key_env: str = ""
    kind: str = "openai"
    model: str = ""
    models: dict[str, str] = field(default_factory=dict)
    timeout: float = 90.0
    json_mode: bool = True
    max_concurrency: int = 4
    priority: int = 0
    azure_api_version: str = "2024-10-21"
    extra_headers: dict[str, str] = field(default_factory=dict)

    def model_for(self, agent: str) -> str:
        return self.models.get(agent) or self.model

    @property
    def configured(self) -> bool:
        return bool(self.base_url and self.model)


def _providers_from_env() -> list[ProviderConfig]:
    raw = _json("NEXUS_PROVIDERS", None)
    providers: list[ProviderConfig] = []

    if isinstance(raw, list):
        for index, item in enumerate(raw):
            if not isinstance(item, dict):
                continue
            providers.append(ProviderConfig(
                name=str(item.get("name") or f"provider-{index}"),
                base_url=str(item.get("base_url") or "").rstrip("/"),
                api_key=str(item.get("api_key") or item.get("key") or ""),
                api_key_env=str(item.get("api_key_env") or ""),
                kind=str(item.get("kind") or item.get("type") or "openai"),
                model=str(item.get("model") or ""),
                models={str(k): str(v) for k, v in (item.get("models") or {}).items()},
                timeout=float(item.get("timeout") or 90.0),
                json_mode=bool(item.get("json_mode", True)),
                max_concurrency=int(item.get("max_concurrency") or 4),
                priority=int(item.get("priority") or index),
                azure_api_version=str(item.get("api_version") or item.get("azure_api_version") or "2024-10-21"),
                extra_headers={str(k): str(v) for k, v in (item.get("headers") or item.get("extra_headers") or {}).items()},
            ))

    # Legacy / single-provider environment variables.
    if not providers:
        base = _str("NEXUS_LLM_BASE_URL") or _str("OPENAI_BASE_URL") or _str("GROQ_BASE_URL")
        key = _str("NEXUS_LLM_API_KEY") or _str("OPENAI_API_KEY") or _str("GROQ_API_KEY")
        model = _str("NEXUS_LLM_MODEL") or _str("GROQ_MODEL") or _str("OPENAI_MODEL")

        if base:
            providers.append(ProviderConfig(
                name="primary", base_url=base.rstrip("/"), api_key=key, model=model or "gpt-4o-mini",
                models={
                    "scout": _str("GROQ_MODEL_SCOUT") or _str("NEXUS_MODEL_SCOUT"),
                    "analyst": _str("GROQ_MODEL_ANALYST") or _str("NEXUS_MODEL_ANALYST"),
                    "critic": _str("GROQ_MODEL_CRITIC") or _str("NEXUS_MODEL_CRITIC"),
                    "scribe": _str("GROQ_MODEL_SCRIBE") or _str("NEXUS_MODEL_SCRIBE"),
                },
            ))
        elif key:
            providers.append(ProviderConfig(
                name="groq", base_url="https://api.groq.com/openai/v1", api_key=key,
                model=model or "llama-3.3-70b-versatile",
            ))

    # Native-format presets: presence of the vendor key registers the
    # provider automatically (kind selects the wire adapter in providers.py).
    presets = (
        ("anthropic", "anthropic", "ANTHROPIC_API_KEY", "https://api.anthropic.com",
         _str("ANTHROPIC_MODEL") or "claude-sonnet-4-5", 20),
        ("gemini", "gemini", _str("GOOGLE_API_KEY") and "GOOGLE_API_KEY" or "GEMINI_API_KEY",
         "https://generativelanguage.googleapis.com",
         _str("GEMINI_MODEL") or _str("GOOGLE_MODEL") or "gemini-2.0-flash", 21),
        ("cohere", "cohere", "COHERE_API_KEY", "https://api.cohere.com",
         _str("COHERE_MODEL") or "command-a-03-2025", 22),
    )
    known_names = {p.name for p in providers}
    import os as _os
    for name, kind, env_name, base_url, model, priority in presets:
        if name in known_names or not _os.environ.get(env_name):
            continue
        providers.append(ProviderConfig(
            name=name, base_url=base_url, api_key_env=env_name, kind=kind,
            model=model, priority=priority,
        ))

    azure_endpoint = _str("AZURE_OPENAI_ENDPOINT") or _str("AZURE_OPENAI_BASE_URL")
    azure_key = _str("AZURE_OPENAI_API_KEY")
    azure_deployment = _str("AZURE_OPENAI_DEPLOYMENT") or _str("AZURE_OPENAI_MODEL")
    if azure_endpoint and azure_key and azure_deployment and "azure" not in known_names:
        providers.append(ProviderConfig(
            name="azure", base_url=azure_endpoint.rstrip("/"), api_key=azure_key,
            kind="azure", model=azure_deployment, priority=23,
            azure_api_version=_str("AZURE_OPENAI_API_VERSION") or "2024-10-21",
        ))

    # Local-runtime env presets (model name required; startup scan fills
    # these automatically when the endpoint answers /models).
    local_presets = (
        ("lm-studio", "LMSTUDIO_BASE_URL", "LMSTUDIO_MODEL", "http://127.0.0.1:1234/v1"),
        ("vllm", "VLLM_BASE_URL", "VLLM_MODEL", ""),
        ("llama.cpp", "LLAMACPP_BASE_URL", "LLAMACPP_MODEL", ""),
    )
    for name, base_env, model_env, default_base in local_presets:
        if name in {p.name for p in providers}:
            continue
        base = _str(base_env) or default_base
        model = _str(model_env)
        if base and model:
            providers.append(ProviderConfig(
                name=name, base_url=base.rstrip("/"), api_key="local",
                model=model, timeout=180.0, json_mode=False, priority=45,
            ))

    ollama_host = _str("OLLAMA_HOST")
    if ollama_host and "ollama" not in {p.name for p in providers}:
        host_base = ollama_host.rstrip("/")
        if not host_base.startswith("http"):
            host_base = f"http://{host_base}"
        if "/v1" not in host_base:
            host_base = f"{host_base}/v1"
        providers.append(ProviderConfig(
            name="ollama", base_url=host_base, api_key="ollama",
            model=_str("OLLAMA_MODEL") or _str("NEXUS_OLLAMA_MODEL") or "qwen2.5:14b",
            timeout=180.0, json_mode=False, priority=44,
        ))

    if _bool("NEXUS_OLLAMA_ENABLED", False):
        providers.append(ProviderConfig(
            name="ollama",
            base_url=_str("NEXUS_OLLAMA_URL", "http://127.0.0.1:11434/v1").rstrip("/"),
            api_key="ollama",
            model=_str("NEXUS_OLLAMA_MODEL", "qwen2.5:14b"),
            timeout=_float("NEXUS_OLLAMA_TIMEOUT", 180.0),
            priority=50,
        ))

    return sorted((p for p in providers if p.configured), key=lambda p: p.priority)


# --------------------------------------------------------------------------- #
# settings
# --------------------------------------------------------------------------- #
@dataclass(slots=True)
class Settings:
    # app
    app_name: str = "NEXUS Research"
    version: str = "4.1.0"
    db_path: Path = Path(".nexus/nexus.sqlite")
    cors_origins: list[str] = field(default_factory=lambda: ["*"])
    api_key: str = ""
    auth_mode: str = ""  # "" derives: shared if api_key set else users; or off|shared|users
    allow_registration: bool = True
    secret_key: str = ""  # BYOK encryption; defaults to generated .nexus/secret.key
    log_level: str = "INFO"
    request_id_header: str = "X-Request-ID"

    # limits
    rate_limit_per_minute: int = 120
    max_body_bytes: int = 2 * 1024 * 1024
    max_concurrent_runs: int = 4

    # providers
    providers: list[ProviderConfig] = field(default_factory=list)
    local_model_scan: bool = True
    llm_retries: int = 2
    llm_temperature: float = 0.2

    # network
    user_agent: str = "NEXUS-Research/4.1 (+https://github.com/crastatelvin/nexus-research)"
    http_timeout: float = 20.0
    http_max_bytes: int = 3_000_000
    http_concurrency: int = 12
    per_host_concurrency: int = 2
    per_host_interval: float = 0.6
    respect_robots: bool = True
    allow_private_networks: bool = False
    tor_proxy: str = ""
    http_proxy: str = ""

    # search
    searx_url: str = ""
    brave_api_key: str = ""
    tavily_api_key: str = ""
    bing_api_key: str = ""
    bing_endpoint: str = "https://api.bing.microsoft.com"
    github_token: str = ""
    ahmia_enabled: bool = False
    engines_enabled: list[str] = field(default_factory=lambda: [
        "duckduckgo", "wikipedia", "arxiv", "hackernews", "github",
    ])
    search_cache_ttl: int = 900
    fetch_cache_ttl: int = 21_600

    # research
    default_depth: str = "standard"
    demo_event_delay_ms: int = 90
    max_queries: int = 12
    passage_chars: int = 780
    passage_overlap: int = 140
    retrieval_k: int = 14
    max_claims: int = 60

    # agent swarm (ReAct workers over the deterministic pipeline)
    agent_style: str = "swarm"      # swarm | pipeline
    swarm_agents: str = "auto"      # auto (depth-based) or an integer 1-10
    swarm_max_steps: int = 5        # ReAct steps per worker

    # observability
    metrics_enabled: bool = True
    json_logs: bool = False

    def __post_init__(self) -> None:
        if not self.auth_mode:
            self.auth_mode = "shared" if self.api_key else "users"

    @classmethod
    def from_env(cls) -> "Settings":
        load_dotenv()
        db_raw = _str("NEXUS_DB_PATH", ".nexus/nexus.sqlite")
        origins = _list("CORS_ORIGINS", ["*"])
        return cls(
            app_name=_str("NEXUS_APP_NAME", "NEXUS Research"),
            version=_str("NEXUS_VERSION", "4.1.0"),
            db_path=Path(db_raw),
            cors_origins=origins or ["*"],
            api_key=_str("NEXUS_API_KEY"),
            auth_mode=(_str("NEXUS_AUTH_MODE").lower() or ("shared" if _str("NEXUS_API_KEY") else "users")),
            allow_registration=_bool("NEXUS_ALLOW_REGISTRATION", True),
            secret_key=_str("NEXUS_SECRET_KEY"),
            log_level=_str("NEXUS_LOG_LEVEL", "INFO").upper(),
            rate_limit_per_minute=_int("NEXUS_RATE_LIMIT", 120),
            max_body_bytes=_int("NEXUS_MAX_BODY_BYTES", 2 * 1024 * 1024),
            max_concurrent_runs=_int("NEXUS_MAX_CONCURRENT_RUNS", 4),
            providers=_providers_from_env(),
            local_model_scan=_bool("NEXUS_LOCAL_MODEL_SCAN", True),
            llm_retries=_int("NEXUS_LLM_RETRIES", 2),
            llm_temperature=_float("NEXUS_LLM_TEMPERATURE", 0.2),
            user_agent=_str("NEXUS_USER_AGENT", "NEXUS-Research/4.1 (+https://github.com/crastatelvin/nexus-research)"),
            http_timeout=_float("NEXUS_HTTP_TIMEOUT", 20.0),
            http_max_bytes=_int("NEXUS_HTTP_MAX_BYTES", 3_000_000),
            http_concurrency=_int("NEXUS_HTTP_CONCURRENCY", 12),
            per_host_concurrency=_int("NEXUS_PER_HOST_CONCURRENCY", 2),
            per_host_interval=_float("NEXUS_PER_HOST_INTERVAL", 0.6),
            respect_robots=_bool("NEXUS_RESPECT_ROBOTS", True),
            allow_private_networks=_bool("NEXUS_ALLOW_PRIVATE_NETWORKS", False),
            tor_proxy=_str("NEXUS_TOR_PROXY"),
            http_proxy=_str("NEXUS_HTTP_PROXY"),
            searx_url=_str("NEXUS_SEARXNG_URL"),
            brave_api_key=_str("BRAVE_API_KEY"),
            tavily_api_key=_str("TAVILY_API_KEY"),
            bing_api_key=_str("BING_API_KEY") or _str("AZURE_BING_API_KEY"),
            bing_endpoint=_str("BING_ENDPOINT", "https://api.bing.microsoft.com"),
            github_token=_str("GITHUB_TOKEN"),
            ahmia_enabled=_bool("NEXUS_AHMIA_ENABLED", False),
            engines_enabled=_list("NEXUS_ENGINES", [
                "duckduckgo", "wikipedia", "arxiv", "hackernews", "github",
                "openalex", "crossref", "semanticscholar", "europepmc",
                "mojeek", "gitlab", "stackexchange",
            ]),
            search_cache_ttl=_int("NEXUS_SEARCH_CACHE_TTL", 900),
            fetch_cache_ttl=_int("NEXUS_FETCH_CACHE_TTL", 21_600),
            default_depth=_str("NEXUS_DEFAULT_DEPTH", "standard"),
            demo_event_delay_ms=_int("NEXUS_DEMO_EVENT_DELAY_MS", 90),
            max_queries=_int("NEXUS_MAX_QUERIES", 12),
            passage_chars=_int("NEXUS_PASSAGE_CHARS", 780),
            passage_overlap=_int("NEXUS_PASSAGE_OVERLAP", 140),
            retrieval_k=_int("NEXUS_RETRIEVAL_K", 14),
            max_claims=_int("NEXUS_MAX_CLAIMS", 60),
            agent_style=_str("NEXUS_AGENT_STYLE", "swarm").lower(),
            swarm_agents=_str("NEXUS_SWARM_AGENTS", "auto"),
            swarm_max_steps=max(1, min(12, _int("NEXUS_SWARM_MAX_STEPS", 5))),
            metrics_enabled=_bool("NEXUS_METRICS", True),
            json_logs=_bool("NEXUS_JSON_LOGS", False),
        )

    # -- derived ----------------------------------------------------------- #
    def profile(self, depth: str) -> DepthProfile:
        return DEPTH_PROFILES.get(depth, DEPTH_PROFILES["standard"])

    @property
    def llm_configured(self) -> bool:
        return bool(self.providers)

    @property
    def live_available(self) -> bool:
        return self.llm_configured

    def public(self) -> dict:
        """Safe configuration for the client — never leaks keys."""
        return {
            "app": self.app_name,
            "version": self.version,
            "llm_configured": self.llm_configured,
            "providers": [
                {
                    "name": p.name,
                    "kind": p.kind,
                    "model": p.model,
                    "models": p.models,
                    "base_url": p.base_url,
                    "priority": p.priority,
                }
                for p in self.providers
            ],
            "engines": self.engines_enabled,
            "tiers": ["surface", "academic", "code", "community", "onion"],
            "depths": list(DEPTH_PROFILES.keys()),
            "default_depth": self.default_depth,
            "tor_configured": bool(self.tor_proxy),
            "agent_style": self.agent_style,
            "swarm_agents": self.swarm_agents,
            "swarm_max_steps": self.swarm_max_steps,
            "searx_configured": bool(self.searx_url),
            "auth_required": self.auth_mode != "off",
            "auth_mode": self.auth_mode,
            "registration_open": self.allow_registration,
            "limits": {
                "max_body_bytes": self.max_body_bytes,
                "max_concurrent_runs": self.max_concurrent_runs,
                "rate_limit_per_minute": self.rate_limit_per_minute,
            },
        }
