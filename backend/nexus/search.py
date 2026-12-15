"""Search aggregation across surface, academic, code, community and onion tiers.

Every engine is an adapter with the same contract: ``search(query, limit) ->
list[SearchHit]``. The aggregator fans out concurrently, normalizes URLs, merges
with reciprocal-rank fusion and applies a transparent domain-quality prior.

Engines that need credentials simply do not register without them. Nothing here
scrapes a page that disallows it; the HTTP layer enforces robots.
"""
from __future__ import annotations

import asyncio
import hashlib
import html
import json
import logging
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import datetime, timezone
from urllib.parse import parse_qs, quote, urlencode, unquote, urlsplit, urlunsplit

from .config import Settings, DepthProfile
from .db import Store
from .models import RunOptions
from .net import HttpClient

logger = logging.getLogger("nexus.search")

TRACKING_PARAMS = {
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
    "fbclid", "gclid", "msclkid", "ref", "ref_src", "referrer", "source",
    "mc_cid", "mc_eid", "igshid", "spm", "yclid",
}

TIER_WEIGHT = {
    "academic": 1.10,
    "surface": 1.0,
    "code": 1.0,
    "community": 0.92,
    "onion": 0.8,
}

DOMAIN_QUALITY: dict[str, float] = {
    "arxiv.org": 1.18, "nature.com": 1.20, "science.org": 1.18,
    "ieee.org": 1.12, "acm.org": 1.12, "pubmed.ncbi.nlm.nih.gov": 1.22,
    "nih.gov": 1.14, "who.int": 1.16, "worldbank.org": 1.12, "oecd.org": 1.12,
    "europa.eu": 1.06, "wikipedia.org": 1.06, "github.com": 1.06,
    "reuters.com": 1.16, "apnews.com": 1.16, "bbc.com": 1.10, "bbc.co.uk": 1.10,
    "openalex.org": 1.14, "doi.org": 1.12, "semanticscholar.org": 1.12,
    "europepmc.org": 1.16, "crossref.org": 1.10, "gitlab.com": 1.04,
    "stackoverflow.com": 1.02, "mojeek.com": 0.95,
    "ft.com": 1.08, "economist.com": 1.12, "nytimes.com": 1.06,
    "wsj.com": 1.06, "bloomberg.com": 1.08, "sciencedirect.com": 1.10,
    "springer.com": 1.08, "wiley.com": 1.06, "dl.acm.org": 1.12,
    "medium.com": 0.90, "linkedin.com": 0.76, "pinterest.com": 0.55,
    "quora.com": 0.78, "facebook.com": 0.68, "x.com": 0.70, "twitter.com": 0.70,
    "reddit.com": 0.88, "tiktok.com": 0.6, "youtube.com": 0.85,
    "news.ycombinator.com": 0.98,
}


# --------------------------------------------------------------------------- #
# hit model
# --------------------------------------------------------------------------- #
@dataclass
class SearchHit:
    title: str
    url: str
    snippet: str = ""
    engine: str = ""
    tier: str = "surface"
    rank: int = 0
    published_at: str | None = None
    score: float = 0.0
    extra: dict = field(default_factory=dict)

    @property
    def domain(self) -> str:
        return (urlsplit(self.url).hostname or "").lower()


def canonicalize_url(url: str) -> str:
    if not url:
        return ""
    url = html.unescape(url.strip())
    if url.startswith("//"):
        url = "https:" + url
    try:
        split = urlsplit(url)
    except ValueError:
        return ""
    if split.scheme not in {"http", "https"}:
        return ""

    host = (split.hostname or "").lower().strip(".")
    if host.startswith("www."):
        host = host[4:]
    port = split.port
    netloc = host if not port or port in (80, 443) else f"{host}:{port}"

    path = re.sub(r"/{2,}", "/", split.path).rstrip("/") or "/"
    query_pairs = [
        (k, v) for k, v in parse_qs(split.query, keep_blank_values=True).items()
        if k.lower() not in TRACKING_PARAMS
    ]
    query = urlencode(sorted(query_pairs), doseq=True)
    return urlunsplit((split.scheme, netloc, path, query, ""))


def _unwrap_redirect(url: str) -> str:
    if not url:
        return ""
    if url.startswith("//"):
        url = "https:" + url
    split = urlsplit(url)
    host = (split.hostname or "").lower()
    if host.endswith("duckduckgo.com") and split.path.startswith("/l/"):
        target = parse_qs(split.query).get("uddg", [""])[0]
        if target:
            return unquote(target)
    if host.endswith("google.com") and split.path == "/url":
        target = parse_qs(split.query).get("q", [""])[0]
        if target:
            return target
    return url


def _clean(text: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", text or "")).split())


def _domain_quality(domain: str) -> float:
    if not domain:
        return 1.0
    for known, weight in DOMAIN_QUALITY.items():
        if domain == known or domain.endswith("." + known):
            return weight
    if domain.endswith(".gov"):
        return 1.10
    if domain.endswith(".edu"):
        return 1.08
    if domain.endswith(".onion"):
        return 0.85
    return 1.0


# --------------------------------------------------------------------------- #
# engines
# --------------------------------------------------------------------------- #
class Engine:
    name = "engine"
    tier = "surface"
    query_limit = 99
    requires: tuple[str, ...] = ()

    def __init__(self, settings: Settings, http: HttpClient, store: Store):
        self.settings = settings
        self.http = http
        self.store = store

    def available(self) -> bool:
        return True

    async def search(self, query: str, limit: int, options: RunOptions) -> list[SearchHit]:
        raise NotImplementedError

    async def cached(self, key: str, ttl: int, factory, options=None):
        if options is not None and getattr(options, "incognito", False):
            return await factory()  # privacy: never read/write the shared search cache
        cached = await self.store.cache_get(key)
        if isinstance(cached, list):
            return [
                SearchHit(**item)
                for item in cached
            ]
        hits = await factory()
        await self.store.cache_set(key, [h.__dict__ for h in hits], ttl)
        return hits


class DuckDuckGo(Engine):
    name = "duckduckgo"
    tier = "surface"

    async def search(self, query: str, limit: int, options: RunOptions) -> list[SearchHit]:
        key = f"search:ddg:{hashlib.sha1(f'{query}|{limit}|{options.safe_search}'.encode()).hexdigest()}"
        return await self.cached(key, self.settings.search_cache_ttl,
                                 lambda: self._search(query, limit, options))

    async def _search(self, query: str, limit: int, options: RunOptions) -> list[SearchHit]:
        hits = await self._html_endpoint("https://html.duckduckgo.com/html/", query, limit, options)
        if not hits:
            hits = await self._html_endpoint("https://lite.duckduckgo.com/lite/", query, limit, options)
        return hits[:limit]

    async def _html_endpoint(self, endpoint: str, query: str, limit: int,
                             options: RunOptions) -> list[SearchHit]:
        from bs4 import BeautifulSoup

        payload = {"q": query, "kl": "us-en"}
        if options.safe_search:
            payload["kp"] = "1"
        result = await self.http.post(endpoint, data=payload, max_bytes=900_000)
        if not result.ok or not result.text:
            return []

        soup = BeautifulSoup(result.text, "html.parser")
        hits: list[SearchHit] = []

        candidates = soup.select("div.result") or soup.select("tr")
        for index, node in enumerate(candidates):
            anchor = node.select_one("a.result__a") or node.select_one("a.result-link") or node.select_one("a")
            if anchor is None:
                continue
            href = _unwrap_redirect(anchor.get("href") or "")
            title = _clean(anchor.get_text(" ", strip=True))
            if not href.startswith("http") or not title:
                continue
            snippet_node = (node.select_one("a.result__snippet") or node.select_one(".result__snippet")
                            or node.select_one("td.result-snippet"))
            snippet = _clean(snippet_node.get_text(" ", strip=True)) if snippet_node else ""
            hits.append(SearchHit(
                title=title, url=href, snippet=snippet, engine=self.name,
                tier=self.tier, rank=index,
            ))
        return hits


class Wikipedia(Engine):
    name = "wikipedia"
    tier = "surface"

    async def search(self, query: str, limit: int, options: RunOptions) -> list[SearchHit]:
        lang = options.language if re.fullmatch(r"[a-z]{2,3}", options.language or "") else "en"
        params = urlencode({
            "action": "query", "list": "search", "srsearch": query,
            "srlimit": max(1, min(limit, 10)), "format": "json", "origin": "*",
        })
        data = await self.http.get_json(
            f"https://{lang}.wikipedia.org/w/api.php?{params}",
            ttl=self.settings.search_cache_ttl,
        )
        if not data:
            return []
        hits = []
        for index, item in enumerate(data.get("query", {}).get("search", [])):
            title = item.get("title") or ""
            page = title.replace(" ", "_")
            hits.append(SearchHit(
                title=title,
                url=f"https://{lang}.wikipedia.org/wiki/{quote(page, safe='')}",
                snippet=_clean(item.get("snippet", "")),
                engine=self.name, tier=self.tier, rank=index,
                published_at=item.get("timestamp"),
            ))
        return hits


class Arxiv(Engine):
    name = "arxiv"
    tier = "academic"

    async def search(self, query: str, limit: int, options: RunOptions) -> list[SearchHit]:
        ns = {"a": "http://www.w3.org/2005/Atom"}
        params = urlencode({
            "search_query": f'all:"{query}"',
            "start": 0, "max_results": max(1, min(limit, 10)),
            "sortBy": "relevance",
        })
        result = await self.http.get(
            f"https://export.arxiv.org/api/query?{params}",
            ttl=self.settings.search_cache_ttl, max_bytes=1_200_000,
        )
        if not result.ok:
            return []
        try:
            root = ET.fromstring(result.text)
        except ET.ParseError:
            return []

        hits = []
        for index, entry in enumerate(root.findall("a:entry", ns)):
            title = _clean(entry.findtext("a:title", default="", namespaces=ns))
            summary = _clean(entry.findtext("a:summary", default="", namespaces=ns))
            link = entry.findtext("a:id", default="", namespaces=ns)
            published = entry.findtext("a:published", default="", namespaces=ns)
            authors = [
                _clean(node.findtext("a:name", default="", namespaces=ns))
                for node in entry.findall("a:author", ns)
            ]
            hits.append(SearchHit(
                title=title, url=link, snippet=summary[:500], engine=self.name,
                tier=self.tier, rank=index, published_at=published or None,
                extra={"authors": authors[:4]},
            ))
        return hits


class HackerNews(Engine):
    name = "hackernews"
    tier = "community"

    async def search(self, query: str, limit: int, options: RunOptions) -> list[SearchHit]:
        params = urlencode({"query": query, "hitsPerPage": max(1, min(limit, 10)), "tags": "story"})
        data = await self.http.get_json(
            f"https://hn.algolia.com/api/v1/search?{params}",
            ttl=self.settings.search_cache_ttl,
        )
        if not data:
            return []
        hits = []
        for index, item in enumerate(data.get("hits", [])):
            url = item.get("url") or f"https://news.ycombinator.com/item?id={item.get('objectID')}"
            hits.append(SearchHit(
                title=_clean(item.get("title") or item.get("story_title") or ""),
                url=url,
                snippet=_clean(item.get("story_text") or item.get("comment_text") or "")[:400],
                engine=self.name, tier=self.tier, rank=index,
                published_at=item.get("created_at"),
                extra={"points": item.get("points"), "comments": item.get("num_comments")},
            ))
        return hits


class GitHub(Engine):
    name = "github"
    tier = "code"
    query_limit = 2

    def available(self) -> bool:
        return True

    async def search(self, query: str, limit: int, options: RunOptions) -> list[SearchHit]:
        headers = {"Accept": "application/vnd.github+json"}
        if self.settings.github_token:
            headers["Authorization"] = f"Bearer {self.settings.github_token}"
        params = urlencode({"q": query, "sort": "stars", "order": "desc",
                            "per_page": max(1, min(limit, 10))})
        result = await self.http.get(
            f"https://api.github.com/search/repositories?{params}",
            headers=headers, ttl=self.settings.search_cache_ttl, max_bytes=900_000,
        )
        if not result.ok:
            return []
        try:
            data = json.loads(result.text)
        except json.JSONDecodeError:
            return []
        hits = []
        for index, item in enumerate(data.get("items", [])):
            topics = ", ".join(item.get("topics") or [])
            hits.append(SearchHit(
                title=item.get("full_name") or "",
                url=item.get("html_url") or "",
                snippet=_clean(item.get("description") or topics)[:400],
                engine=self.name, tier=self.tier, rank=index,
                published_at=item.get("pushed_at"),
                extra={"stars": item.get("stargazers_count")},
            ))
        return hits


class SearxNG(Engine):
    name = "searxng"
    tier = "surface"

    def available(self) -> bool:
        return bool(self.settings.searx_url)

    async def search(self, query: str, limit: int, options: RunOptions) -> list[SearchHit]:
        base = self.settings.searx_url.rstrip("/")
        params = urlencode({"q": query, "format": "json", "language": options.language,
                            "safesearch": 1 if options.safe_search else 0})
        data = await self.http.get_json(f"{base}/search?{params}",
                                        ttl=self.settings.search_cache_ttl)
        if not data:
            return []
        hits = []
        for index, item in enumerate((data.get("results") or [])[:limit]):
            hits.append(SearchHit(
                title=_clean(item.get("title") or ""),
                url=item.get("url") or "",
                snippet=_clean(item.get("content") or "")[:400],
                engine=self.name, tier=self.tier, rank=index,
                published_at=item.get("publishedDate"),
            ))
        return hits


class Brave(Engine):
    name = "brave"
    tier = "surface"
    query_limit = 3

    def available(self) -> bool:
        return bool(self.settings.brave_api_key)

    async def search(self, query: str, limit: int, options: RunOptions) -> list[SearchHit]:
        params = urlencode({
            "q": query, "count": max(1, min(limit, 10)),
            "safesearch": "strict" if options.safe_search else "moderate",
        })
        result = await self.http.get(
            f"https://api.search.brave.com/res/v1/web/search?{params}",
            headers={"X-Subscription-Token": self.settings.brave_api_key,
                     "Accept": "application/json"},
            ttl=self.settings.search_cache_ttl,
        )
        if not result.ok:
            return []
        try:
            data = json.loads(result.text)
        except json.JSONDecodeError:
            return []
        hits = []
        for index, item in enumerate((data.get("web", {}).get("results") or [])[:limit]):
            hits.append(SearchHit(
                title=_clean(item.get("title") or ""),
                url=item.get("url") or "",
                snippet=_clean(item.get("description") or "")[:400],
                engine=self.name, tier=self.tier, rank=index,
                published_at=item.get("age"),
            ))
        return hits


class Tavily(Engine):
    name = "tavily"
    tier = "surface"
    query_limit = 3

    def available(self) -> bool:
        return bool(self.settings.tavily_api_key)

    async def search(self, query: str, limit: int, options: RunOptions) -> list[SearchHit]:
        result = await self.http.post(
            "https://api.tavily.com/search",
            json_body={
                "api_key": self.settings.tavily_api_key,
                "query": query,
                "max_results": max(1, min(limit, 10)),
                "search_depth": "advanced",
                "include_answer": False,
                "include_raw_content": False,
            },
            max_bytes=900_000,
        )
        if not result.ok:
            return []
        try:
            data = json.loads(result.text)
        except json.JSONDecodeError:
            return []
        hits = []
        for index, item in enumerate((data.get("results") or [])[:limit]):
            hits.append(SearchHit(
                title=_clean(item.get("title") or ""),
                url=item.get("url") or "",
                snippet=_clean(item.get("content") or "")[:400],
                engine=self.name, tier=self.tier, rank=index,
                published_at=item.get("published_date"),
                score=float(item.get("score") or 0.0),
            ))
        return hits


class Ahmia(Engine):
    """Onion index (clearnet gateway). Experimental; requires opt-in."""
    name = "ahmia"
    tier = "onion"

    def available(self) -> bool:
        return self.settings.ahmia_enabled

    async def search(self, query: str, limit: int, options: RunOptions) -> list[SearchHit]:
        from bs4 import BeautifulSoup

        params = urlencode({"q": query})
        result = await self.http.get(
            f"https://ahmia.fi/search/?{params}",
            ttl=self.settings.search_cache_ttl, max_bytes=1_200_000,
        )
        if not result.ok:
            return []
        soup = BeautifulSoup(result.text, "html.parser")
        hits = []
        for index, node in enumerate(soup.select("li.result, div.result")):
            anchor = node.select_one("h4 a") or node.select_one("a")
            if anchor is None:
                continue
            href = anchor.get("href") or ""
            if href.startswith("/"):
                href = "https://ahmia.fi" + href
            if ".onion" not in href and "ahmia.fi/redirect" not in href:
                continue
            summary = node.select_one("p")
            hits.append(SearchHit(
                title=_clean(anchor.get_text(" ", strip=True)),
                url=href,
                snippet=_clean(summary.get_text(" ", strip=True)) if summary else "",
                engine=self.name, tier=self.tier, rank=index,
            ))
            if len(hits) >= limit:
                break
        return hits



class OpenAlex(Engine):
    """Deep-web DB connector: OpenAlex scholarly graph."""

    name = "openalex"
    tier = "academic"

    def _parse(self, data: dict, limit: int) -> list[SearchHit]:
        hits = []
        for index, item in enumerate((data or {}).get("results", [])[:limit]):
            doi = item.get("doi") or ""
            location = item.get("primary_location") or {}
            url = location.get("landing_page_url") or doi or item.get("id") or ""
            year = item.get("publication_year")
            hits.append(SearchHit(
                title=_clean(item.get("title") or item.get("display_name") or ""),
                url=url, snippet="", engine=self.name, tier=self.tier, rank=index,
                published_at=f"{year}-01-01" if year else None,
                extra={"doi": doi.removeprefix("https://doi.org/") or None,
                       "openalex_id": item.get("id")},
            ))
        return hits

    async def search(self, query: str, limit: int, options: RunOptions) -> list[SearchHit]:
        params = urlencode({"search": query, "per-page": max(1, min(limit, 10)),
                            "select": "id,title,display_name,publication_year,doi,primary_location"})
        data = await self.http.get_json(
            f"https://api.openalex.org/works?{params}",
            ttl=self.settings.search_cache_ttl,
            headers={"User-Agent": self.settings.user_agent},
        )
        return self._parse(data or {}, limit)


class Crossref(Engine):
    """Deep-web DB connector: Crossref DOI metadata."""

    name = "crossref"
    tier = "academic"

    def _parse(self, data: dict, limit: int) -> list[SearchHit]:
        items = ((data or {}).get("message") or {}).get("items", [])[:limit]
        hits = []
        for index, item in enumerate(items):
            doi = item.get("DOI") or ""
            title = (item.get("title") or [""])[0]
            published = ((item.get("published-print") or item.get("published-online") or {})
                         .get("date-parts") or [[None]])[0][0]
            hits.append(SearchHit(
                title=_clean(title), url=f"https://doi.org/{doi}" if doi else (item.get("URL") or ""),
                snippet="", engine=self.name, tier=self.tier, rank=index,
                published_at=f"{published}-01-01" if isinstance(published, int) else None,
                extra={"doi": doi or None},
            ))
        return hits

    async def search(self, query: str, limit: int, options: RunOptions) -> list[SearchHit]:
        params = urlencode({"query": query, "rows": max(1, min(limit, 10)),
                            "select": "DOI,title,URL,published-print,published-online"})
        data = await self.http.get_json(
            f"https://api.crossref.org/works?{params}",
            ttl=self.settings.search_cache_ttl,
            headers={"User-Agent": self.settings.user_agent},
        )
        return self._parse(data or {}, limit)


class SemanticScholar(Engine):
    """Deep-web DB connector: Semantic Scholar paper search."""

    name = "semanticscholar"
    tier = "academic"

    def _parse(self, data: dict, limit: int) -> list[SearchHit]:
        hits = []
        for index, item in enumerate((data or {}).get("data", [])[:limit]):
            abstract = item.get("abstract") or ((item.get("tldr") or {}).get("text") or "")
            hits.append(SearchHit(
                title=_clean(item.get("title") or ""), url=item.get("url") or "",
                snippet=_clean(abstract)[:400], engine=self.name, tier=self.tier, rank=index,
                published_at=item.get("publicationDate"),
                extra={"paper_id": item.get("paperId")},
            ))
        return hits

    async def search(self, query: str, limit: int, options: RunOptions) -> list[SearchHit]:
        params = urlencode({"query": query, "limit": max(1, min(limit, 10)),
                            "fields": "title,url,publicationDate,abstract,tldr"})
        data = await self.http.get_json(
            f"https://api.semanticscholar.org/graph/v1/paper/search?{params}",
            ttl=self.settings.search_cache_ttl,
        )
        return self._parse(data or {}, limit)


class EuropePMC(Engine):
    """Deep-web DB connector: Europe PMC life-sciences index."""

    name = "europepmc"
    tier = "academic"

    def _parse(self, data: dict, limit: int) -> list[SearchHit]:
        results = (((data or {}).get("resultList") or {}).get("result") or [])[:limit]
        hits = []
        for index, item in enumerate(results):
            pmid = item.get("pmid") or ""
            doi = item.get("doi") or ""
            url = (f"https://europepmc.org/article/MED/{pmid}" if pmid
                   else f"https://doi.org/{doi}" if doi else item.get("fullTextUrlList") or "")
            hits.append(SearchHit(
                title=_clean(item.get("title") or ""), url=url if isinstance(url, str) else "",
                snippet=_clean(item.get("abstractText") or "")[:400],
                engine=self.name, tier=self.tier, rank=index,
                published_at=f"{item['pubYear']}-01-01" if item.get("pubYear") else None,
                extra={"doi": doi or None, "pmid": pmid or None},
            ))
        return hits

    async def search(self, query: str, limit: int, options: RunOptions) -> list[SearchHit]:
        params = urlencode({"query": query, "format": "json",
                            "pageSize": max(1, min(limit, 10)), "resultType": "core"})
        data = await self.http.get_json(
            f"https://www.ebi.ac.uk/europepmc/webservices/rest/search?{params}",
            ttl=self.settings.search_cache_ttl,
        )
        return self._parse(data or {}, limit)


class Mojeek(Engine):
    """Independent-index search (HTML; degrades gracefully)."""

    name = "mojeek"
    tier = "surface"

    def _parse_html(self, text: str, limit: int) -> list[SearchHit]:
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(text or "", "html.parser")
        hits = []
        for anchor in soup.select("h2 a[href], a.title[href]"):
            href = anchor.get("href") or ""
            if href.startswith("/") or not href.startswith("http"):
                continue
            snippet_node = anchor.find_parent(["li", "div"])
            snippet = _clean(snippet_node.get_text(" "))[:400] if snippet_node else ""
            hits.append(SearchHit(title=_clean(anchor.get_text(" ")), url=href,
                                  snippet=snippet, engine=self.name, tier=self.tier,
                                  rank=len(hits)))
            if len(hits) >= limit:
                break
        return hits

    async def search(self, query: str, limit: int, options: RunOptions) -> list[SearchHit]:
        params = urlencode({"q": query, "fmt": "json"})
        data = await self.http.get_json(
            f"https://www.mojeek.com/search?{params}",
            ttl=self.settings.search_cache_ttl,
        )
        if isinstance(data, dict) and data.get("results"):
            hits = []
            for index, item in enumerate(data["results"][:limit]):
                hits.append(SearchHit(title=_clean(item.get("title") or ""),
                                      url=item.get("url") or "",
                                      snippet=_clean(item.get("snippet") or item.get("description") or "")[:400],
                                      engine=self.name, tier=self.tier, rank=index))
            return hits
        params = urlencode({"q": query})
        result = await self.http.get(f"https://www.mojeek.com/search?{params}",
                                     ttl=self.settings.search_cache_ttl, max_bytes=600_000)
        return self._parse_html(result.text, limit) if result.ok else []


class GitLab(Engine):
    name = "gitlab"
    tier = "code"

    def _parse(self, data, limit: int) -> list[SearchHit]:
        hits = []
        for index, item in enumerate((data or [])[:limit]):
            path = item.get("path_with_namespace") or ""
            hits.append(SearchHit(
                title=item.get("name_with_namespace") or item.get("name") or "",
                url=item.get("web_url") or (f"https://gitlab.com/{path}" if path else ""),
                snippet=_clean(item.get("description") or "")[:400],
                engine=self.name, tier=self.tier, rank=index,
                published_at=item.get("last_activity_at"),
                extra={"stars": item.get("star_count")},
            ))
        return hits

    async def search(self, query: str, limit: int, options: RunOptions) -> list[SearchHit]:
        params = urlencode({"search": query, "per_page": max(1, min(limit, 10))})
        data = await self.http.get_json(
            f"https://gitlab.com/api/v4/projects?{params}",
            ttl=self.settings.search_cache_ttl,
        )
        return self._parse(data, limit)


class StackExchange(Engine):
    name = "stackexchange"
    tier = "community"

    def _parse(self, data: dict, limit: int) -> list[SearchHit]:
        hits = []
        for index, item in enumerate((data or {}).get("items", [])[:limit]):
            hits.append(SearchHit(
                title=_clean(item.get("title") or ""), url=item.get("link") or "",
                snippet="", engine=self.name, tier=self.tier, rank=index,
                published_at=item.get("creation_date") and str(item["creation_date"]) or None,
                extra={"score": item.get("score"), "answers": item.get("answer_count")},
            ))
        return hits

    async def search(self, query: str, limit: int, options: RunOptions) -> list[SearchHit]:
        params = urlencode({"q": query, "site": "stackoverflow", "pagesize": max(1, min(limit, 10)),
                            "order": "desc", "sort": "relevance"})
        data = await self.http.get_json(
            f"https://api.stackexchange.com/2.3/search/advanced?{params}",
            ttl=self.settings.search_cache_ttl,
        )
        return self._parse(data or {}, limit)


class Bing(Engine):
    """Azure Bing Web Search (key-gated; endpoint configurable)."""

    name = "bing"
    tier = "surface"

    def available(self) -> bool:
        return bool(self.settings.bing_api_key)

    def _parse(self, data: dict, limit: int) -> list[SearchHit]:
        pages = ((data or {}).get("webPages") or {}).get("value", [])[:limit]
        hits = []
        for index, item in enumerate(pages):
            hits.append(SearchHit(
                title=_clean(item.get("name") or ""), url=item.get("url") or "",
                snippet=_clean(item.get("snippet") or "")[:400],
                engine=self.name, tier=self.tier, rank=index,
                published_at=item.get("datePublished"),
            ))
        return hits

    async def search(self, query: str, limit: int, options: RunOptions) -> list[SearchHit]:
        params = urlencode({"q": query, "count": max(1, min(limit, 10)), "responseFilter": "Webpages"})
        data = await self.http.get_json(
            f"{self.settings.bing_endpoint.rstrip('/')}/v7.0/search?{params}",
            ttl=self.settings.search_cache_ttl,
            headers={"Ocp-Apim-Subscription-Key": self.settings.bing_api_key},
        )
        return self._parse(data or {}, limit)


ENGINE_CLASSES = {
    "duckduckgo": DuckDuckGo,
    "wikipedia": Wikipedia,
    "arxiv": Arxiv,
    "hackernews": HackerNews,
    "github": GitHub,
    "searxng": SearxNG,
    "brave": Brave,
    "tavily": Tavily,
    "ahmia": Ahmia,
    "openalex": OpenAlex,
    "crossref": Crossref,
    "semanticscholar": SemanticScholar,
    "europepmc": EuropePMC,
    "mojeek": Mojeek,
    "gitlab": GitLab,
    "stackexchange": StackExchange,
    "bing": Bing,
}


# --------------------------------------------------------------------------- #
# aggregator
# --------------------------------------------------------------------------- #
class SearchAggregator:
    def __init__(self, settings: Settings, http: HttpClient, store: Store):
        self.settings = settings
        self.http = http
        self.store = store
        self.engines = {
            name: cls(settings, http, store)
            for name, cls in ENGINE_CLASSES.items()
            if name in settings.engines_enabled or name in {"searxng", "brave", "tavily", "ahmia", "bing"}
        }

    def enabled_engines(self) -> list[str]:
        return [name for name, engine in self.engines.items() if engine.available()]

    def select_engines(self, options: RunOptions) -> list[Engine]:
        explicit = [e for e in options.engines if e in self.engines]
        if explicit:
            return [self.engines[name] for name in explicit if self.engines[name].available()]
        selected = []
        for name, engine in self.engines.items():
            if not engine.available():
                continue
            if engine.tier in options.tiers:
                selected.append(engine)
        if selected:
            return selected
        fallback = self.engines.get("duckduckgo")
        return [fallback] if fallback and fallback.available() else []

    async def search(self, queries: list[str], options: RunOptions,
                     profile: DepthProfile) -> tuple[list[SearchHit], list[str]]:
        engines = self.select_engines(options)
        if not engines or not queries:
            return [], []

        tasks: list[asyncio.Task] = []
        meta: list[tuple[str, Engine]] = []
        for engine in engines:
            for query in queries[: engine.query_limit]:
                tasks.append(asyncio.create_task(self._safe_search(engine, query, options, profile)))
                meta.append((query, engine))

        raw = await asyncio.gather(*tasks, return_exceptions=True)
        merged: dict[str, SearchHit] = {}
        engine_ranks: dict[str, list[str]] = {}
        used: set[str] = set()

        for (query, engine), result in zip(meta, raw):
            if isinstance(result, Exception) or not result:
                continue
            used.add(engine.name)
            usable = 0
            for position, hit in enumerate(result):
                url = canonicalize_url(hit.url)
                if not url:
                    continue
                usable += 1
                if url in merged:
                    existing = merged[url]
                    # Keep the richer snippet, accumulate fusion later.
                    if len(hit.snippet) > len(existing.snippet):
                        existing.snippet = hit.snippet
                    continue
                hit.url = url
                hit.rank = position
                merged[url] = hit
                engine_ranks.setdefault(url, []).append(engine.name)
            if usable == 0:
                logger.debug("engine %s returned nothing for %r", engine.name, query)

        hits = list(merged.values())
        for hit in hits:
            rrf = sum(1.0 / (60 + (i + 1)) for i in range(len(engine_ranks.get(hit.url, []))))
            tier = TIER_WEIGHT.get(hit.tier, 1.0)
            quality = _domain_quality(hit.domain)
            recency = _recency_boost(hit.published_at, options.recency_days)
            hit.score = round((rrf * 100) * tier * quality * recency, 4)

        hits = self._filter(hits, options)
        hits.sort(key=lambda h: h.score, reverse=True)
        return hits, sorted(used)

    async def _safe_search(self, engine: Engine, query: str, options: RunOptions,
                           profile: DepthProfile) -> list[SearchHit]:
        try:
            return await asyncio.wait_for(
                engine.search(query, profile.per_engine, options), timeout=18.0,
            )
        except Exception as exc:  # noqa: BLE001 - a dead engine must not kill the run
            logger.info("engine %s failed on %r: %s", engine.name, query, exc)
            return []

    def _filter(self, hits: list[SearchHit], options: RunOptions) -> list[SearchHit]:
        include = [d.lstrip(".") for d in options.include_domains]
        exclude = [d.lstrip(".") for d in options.exclude_domains]
        seen_titles: set[str] = set()
        filtered: list[SearchHit] = []

        for hit in hits:
            domain = hit.domain
            if include and not any(domain == d or domain.endswith("." + d) for d in include):
                continue
            if exclude and any(domain == d or domain.endswith("." + d) for d in exclude):
                continue
            title_key = re.sub(r"[^a-z0-9]+", "", hit.title.lower())[:70]
            if title_key and title_key in seen_titles:
                continue
            if options.recency_days and hit.published_at:
                if _is_stale(hit.published_at, options.recency_days):
                    continue
            seen_titles.add(title_key)
            filtered.append(hit)
        return filtered


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def _parse_date(value: str | None) -> datetime | None:
    if not value:
        return None
    text = str(value).strip()
    for fmt in ("%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%d",
                "%Y/%m/%d", "%d %b %Y", "%B %d, %Y"):
        try:
            parsed = datetime.strptime(text[:len(datetime.now().strftime(fmt))], fmt)
            return parsed.replace(tzinfo=parsed.tzinfo or timezone.utc)
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None


def _is_stale(value: str, recency_days: int) -> bool:
    parsed = _parse_date(value)
    if parsed is None:
        return False
    age = datetime.now(tz=timezone.utc) - parsed
    return age.days > recency_days


def _recency_boost(value: str | None, recency_days: int | None) -> float:
    parsed = _parse_date(value)
    if parsed is None:
        return 1.0
    age_days = max(0, (datetime.now(tz=timezone.utc) - parsed).days)
    if age_days <= 30:
        return 1.10
    if age_days <= 180:
        return 1.05
    if age_days <= 730:
        return 1.0
    return 0.94
