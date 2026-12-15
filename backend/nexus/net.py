"""Network layer: pooled HTTP, politeness, caching, SSRF guard, Tor.

This is intentionally the only module that talks to the outside world. Every
outbound request flows through:

* a shared HTTP/2 connection pool
* a per-host token bucket + concurrency cap
* robots.txt (cached, longest-match rules)
* a redirect-aware private-network guard
* a byte cap enforced while streaming
* an ETag-aware response cache
"""
from __future__ import annotations

import asyncio
import ipaddress
import json
import logging
import re
import socket
import time
from collections import defaultdict
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import httpx

from .config import Settings
from .db import Store

logger = logging.getLogger("nexus.net")

ALLOWED_CONTENT = (
    "text/html", "application/xhtml+xml", "text/plain", "application/json",
    "application/xml", "text/xml", "application/rss+xml", "text/markdown",
)

BLOCKED_HOSTS = {
    "localhost", "metadata.google.internal", "metadata.google.com",
    "169.254.169.254", "instance-data",
}


# --------------------------------------------------------------------------- #
# result
# --------------------------------------------------------------------------- #
@dataclass
class FetchResult:
    url: str
    final_url: str = ""
    status: int = 0
    content_type: str = ""
    text: str = ""
    from_cache: bool = False
    elapsed_ms: int = 0
    truncated: bool = False
    ok: bool = False
    error: str = ""

    @property
    def is_html(self) -> bool:
        return "html" in self.content_type or self.content_type == ""

    @property
    def is_json(self) -> bool:
        return "json" in self.content_type


# --------------------------------------------------------------------------- #
# robots
# --------------------------------------------------------------------------- #
class RobotsRules:
    __slots__ = ("allow", "disallow", "crawl_delay")

    def __init__(self) -> None:
        self.allow: list[str] = []
        self.disallow: list[str] = []
        self.crawl_delay: float = 0.0

    def permitted(self, path: str) -> bool:
        def matches(rule: str, target: str) -> bool:
            pattern = re.escape(rule).replace(r"\*", ".*")
            if pattern.endswith(r"\$"):
                pattern = pattern[:-2] + "$"
            else:
                pattern += ".*"
            return re.match(pattern, target) is not None

        allow_len = max((len(r) for r in self.allow if matches(r, path)), default=-1)
        disallow_len = max((len(r) for r in self.disallow if matches(r, path)), default=-1)
        if disallow_len == -1:
            return True
        return allow_len >= disallow_len


def parse_robots(text: str, user_agent: str = "nexus") -> RobotsRules:
    rules = RobotsRules()
    active = False
    agent_token = user_agent.lower()

    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or ":" not in line:
            continue
        key, _, value = line.partition(":")
        key = key.strip().lower()
        value = value.strip()

        if key == "user-agent":
            token = value.lower()
            active = token == "*" or token in agent_token or agent_token in token
        elif active and key == "disallow" and value:
            rules.disallow.append(value)
        elif active and key == "allow" and value:
            rules.allow.append(value)
        elif active and key == "crawl-delay":
            try:
                rules.crawl_delay = float(value)
            except ValueError:
                pass
    return rules


class RobotsCache:
    def __init__(self, http: "HttpClient", ttl: int = 3600):
        self.http = http
        self.ttl = ttl
        self._cache: dict[str, tuple[RobotsRules, float]] = {}
        self._locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)

    async def rules_for(self, url: str) -> RobotsRules:
        split = urlsplit(url)
        origin = f"{split.scheme}://{split.netloc}"
        now = time.monotonic()
        cached = self._cache.get(origin)
        if cached and cached[1] > now:
            return cached[0]

        async with self._locks[origin]:
            cached = self._cache.get(origin)
            if cached and cached[1] > now:
                return cached[0]

            rules = RobotsRules()
            try:
                result = await self.http.get(
                    f"{origin}/robots.txt", use_cache=True, ttl=self.ttl,
                    ignore_robots=True, max_bytes=200_000,
                )
                if result.ok and result.status < 400:
                    rules = parse_robots(result.text, self.http.settings.user_agent)
            except Exception:  # noqa: BLE001 - unreachable robots == permissive
                pass
            self._cache[origin] = (rules, now + self.ttl)
            return rules


# --------------------------------------------------------------------------- #
# politeness
# --------------------------------------------------------------------------- #
class HostLimiter:
    def __init__(self, concurrency: int, interval: float):
        self.concurrency = max(1, concurrency)
        self.interval = max(0.0, interval)
        self._semaphores: dict[str, asyncio.Semaphore] = {}
        self._next_at: dict[str, float] = {}
        self._locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)

    def _sem(self, host: str) -> asyncio.Semaphore:
        return self._semaphores.setdefault(host, asyncio.Semaphore(self.concurrency))

    async def acquire(self, host: str, interval: float | None = None) -> asyncio.Semaphore:
        sem = self._sem(host)
        await sem.acquire()
        gap = self.interval if interval is None else max(self.interval, interval)
        if gap > 0:
            async with self._locks[host]:
                now = time.monotonic()
                wait = self._next_at.get(host, 0.0) - now
                if wait > 0:
                    await asyncio.sleep(min(wait, 5.0))
                self._next_at[host] = time.monotonic() + gap
        return sem


# --------------------------------------------------------------------------- #
# SSRF guard
# --------------------------------------------------------------------------- #
class NetworkGuard:
    def __init__(self, allow_private: bool):
        self.allow_private = allow_private
        self._cache: dict[str, tuple[bool, float]] = {}

    async def is_public(self, host: str) -> bool:
        if self.allow_private:
            return True
        host = (host or "").lower().strip("[]")
        if not host:
            return False
        if host in BLOCKED_HOSTS or host.endswith(".local") or host.endswith(".internal"):
            return False

        now = time.monotonic()
        cached = self._cache.get(host)
        if cached and cached[1] > now:
            return cached[0]

        try:
            addresses = await asyncio.to_thread(
                socket.getaddrinfo, host, None, proto=socket.IPPROTO_TCP
            )
        except socket.gaierror:
            self._cache[host] = (False, now + 60)
            return False

        verdict = True
        for family, _, _, _, sockaddr in addresses:
            try:
                ip = ipaddress.ip_address(sockaddr[0])
            except ValueError:
                verdict = False
                break
            if (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved
                    or ip.is_multicast or ip.is_unspecified):
                verdict = False
                break
        self._cache[host] = (verdict, now + 120)
        return verdict


# --------------------------------------------------------------------------- #
# client
# --------------------------------------------------------------------------- #
class HttpClient:
    def __init__(self, settings: Settings, store: Store):
        self.settings = settings
        self.store = store
        self.guard = NetworkGuard(settings.allow_private_networks)
        self.limiter = HostLimiter(settings.per_host_concurrency, settings.per_host_interval)
        self._client: httpx.AsyncClient | None = None
        self._tor: httpx.AsyncClient | None = None
        self._robots: RobotsCache | None = None
        self.stats = {"requests": 0, "cache_hits": 0, "bytes": 0, "errors": 0, "blocked": 0}

    async def start(self) -> None:
        limits = httpx.Limits(
            max_connections=self.settings.http_concurrency * 2,
            max_keepalive_connections=self.settings.http_concurrency,
            keepalive_expiry=30.0,
        )
        timeout = httpx.Timeout(self.settings.http_timeout, connect=8.0)
        headers = {
            "User-Agent": self.settings.user_agent,
            "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        }
        proxy = self.settings.http_proxy or None
        self._client = httpx.AsyncClient(
            limits=limits, timeout=timeout, headers=headers,
            follow_redirects=True, http2=True, proxy=proxy,
        )
        if self.settings.tor_proxy:
            try:
                self._tor = httpx.AsyncClient(
                    limits=httpx.Limits(max_connections=8, max_keepalive_connections=4),
                    timeout=httpx.Timeout(45.0, connect=20.0),
                    headers=headers, follow_redirects=True,
                    proxy=self.settings.tor_proxy,
                )
                logger.info("Tor proxy active: %s", self.settings.tor_proxy)
            except Exception as exc:  # noqa: BLE001
                logger.warning("Tor proxy unavailable (%s); .onion disabled", exc)
                self._tor = None
        self._robots = RobotsCache(self)

    async def close(self) -> None:
        if self._client:
            await self._client.aclose()
        if self._tor:
            await self._tor.aclose()

    # -- request ----------------------------------------------------------- #
    async def get(
        self,
        url: str,
        *,
        use_cache: bool = True,
        ttl: int | None = None,
        headers: dict[str, str] | None = None,
        max_bytes: int | None = None,
        ignore_robots: bool = False,
        tor: bool = False,
        timeout: float | None = None,
    ) -> FetchResult:
        return await self._request(
            "GET", url, use_cache=use_cache, ttl=ttl, headers=headers,
            max_bytes=max_bytes, ignore_robots=ignore_robots, tor=tor, timeout=timeout,
        )

    async def post(
        self,
        url: str,
        *,
        data: dict[str, str] | None = None,
        json_body: Any = None,
        headers: dict[str, str] | None = None,
        ignore_robots: bool = True,
        timeout: float | None = None,
        max_bytes: int | None = None,
    ) -> FetchResult:
        return await self._request(
            "POST", url, data=data, json_body=json_body, headers=headers,
            use_cache=False, ignore_robots=ignore_robots, timeout=timeout,
            max_bytes=max_bytes,
        )

    async def get_json(self, url: str, *, ttl: int | None = None,
                       headers: dict[str, str] | None = None,
                       tor: bool = False) -> Any | None:
        result = await self.get(url, ttl=ttl, headers=headers, tor=tor)
        if not result.ok:
            return None
        try:
            return json.loads(result.text)
        except json.JSONDecodeError:
            return None

    async def get_text(self, url: str, **kwargs) -> str:
        result = await self.get(url, **kwargs)
        return result.text if result.ok else ""

    # -- core -------------------------------------------------------------- #
    async def _request(
        self,
        method: str,
        url: str,
        *,
        data: dict[str, str] | None = None,
        json_body: Any = None,
        use_cache: bool = False,
        ttl: int | None = None,
        headers: dict[str, str] | None = None,
        max_bytes: int | None = None,
        ignore_robots: bool = False,
        tor: bool = False,
        timeout: float | None = None,
    ) -> FetchResult:
        started = time.monotonic()
        result = FetchResult(url=url)

        if not url.lower().startswith(("http://", "https://")):
            result.error = "unsupported scheme"
            return result

        split = urlsplit(url)
        host = split.hostname or ""
        is_onion = host.endswith(".onion")
        if is_onion:
            if self._tor is None:
                result.error = "onion address requires a configured Tor proxy"
                self.stats["blocked"] += 1
                return result
            tor = True

        if not tor and not await self.guard.is_public(host):
            result.error = "blocked by network guard"
            self.stats["blocked"] += 1
            return result

        if self.settings.respect_robots and not ignore_robots and self._robots:
            rules = await self._robots.rules_for(url)
            if not rules.permitted(split.path or "/"):
                result.error = "disallowed by robots.txt"
                self.stats["blocked"] += 1
                return result
            if rules.crawl_delay > 0:
                self.limiter.interval = max(self.limiter.interval, rules.crawl_delay)

        cache_key = f"http:{method}:{url}"
        cached = await self.store.cache_get(cache_key) if (use_cache and method == "GET") else None
        if isinstance(cached, dict) and cached.get("text"):
            age = time.time() - float(cached.get("stored_at", 0))
            if age < (ttl if ttl is not None else self.settings.fetch_cache_ttl):
                result.text = cached["text"]
                result.status = int(cached.get("status", 200))
                result.content_type = cached.get("content_type", "")
                result.final_url = cached.get("final_url", url)
                result.ok = True
                result.from_cache = True
                result.elapsed_ms = int((time.monotonic() - started) * 1000)
                self.stats["cache_hits"] += 1
                return result

        client = self._tor if tor else self._client
        if client is None:
            result.error = "http client not started"
            return result

        request_headers = dict(headers or {})
        if isinstance(cached, dict) and cached.get("etag"):
            request_headers["If-None-Match"] = cached["etag"]
        if isinstance(cached, dict) and cached.get("last_modified"):
            request_headers["If-Modified-Since"] = cached["last_modified"]

        sem = await self.limiter.acquire(host)
        try:
            async with client.stream(
                method, url, data=data,
                json=json_body if json_body is not None else None,
                headers=request_headers,
                timeout=timeout or self.settings.http_timeout,
            ) as response:
                if response.status_code == 304 and isinstance(cached, dict):
                    result.text = cached["text"]
                    result.status = int(cached.get("status", 200))
                    result.content_type = cached.get("content_type", "")
                    result.ok = True
                    result.from_cache = True
                    result.elapsed_ms = int((time.monotonic() - started) * 1000)
                    self.stats["cache_hits"] += 1
                    return result

                cap = max_bytes or self.settings.http_max_bytes
                content_type = (response.headers.get("content-type") or "").split(";")[0].strip().lower()
                chunks: list[bytes] = []
                size = 0
                truncated = False
                async for chunk in response.aiter_bytes():
                    if not chunk:
                        continue
                    if size + len(chunk) > cap:
                        chunks.append(chunk[: cap - size])
                        truncated = True
                        break
                    chunks.append(chunk)
                    size += len(chunk)

                raw = b"".join(chunks)
                self.stats["bytes"] += len(raw)
                encoding = response.charset_encoding or "utf-8"
                try:
                    text = raw.decode(encoding, errors="replace")
                except LookupError:
                    text = raw.decode("utf-8", errors="replace")

                result.status = response.status_code
                result.content_type = content_type
                result.final_url = str(response.url)
                result.text = text
                result.truncated = truncated
                result.ok = 200 <= response.status_code < 300

                # A redirect can land on a private address; re-check the destination.
                final_host = urlsplit(str(response.url)).hostname or ""
                if not tor and final_host != host and not await self.guard.is_public(final_host):
                    result.ok = False
                    result.error = "redirect blocked by network guard"
                    self.stats["blocked"] += 1
                    return result

                if use_cache and method == "GET" and result.ok and len(text) < cap:
                    await self.store.cache_set(cache_key, {
                        "text": text,
                        "status": result.status,
                        "content_type": content_type,
                        "final_url": result.final_url,
                        "etag": response.headers.get("etag", ""),
                        "last_modified": response.headers.get("last-modified", ""),
                        "stored_at": time.time(),
                    }, ttl if ttl is not None else self.settings.fetch_cache_ttl)
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            result.error = f"{type(exc).__name__}: {exc}"
            self.stats["errors"] += 1
        except Exception as exc:  # noqa: BLE001
            result.error = f"{type(exc).__name__}: {exc}"
            self.stats["errors"] += 1
        finally:
            sem.release()

        self.stats["requests"] += 1
        result.elapsed_ms = int((time.monotonic() - started) * 1000)
        if not result.ok and not result.error:
            result.error = f"HTTP {result.status}"
        return result
