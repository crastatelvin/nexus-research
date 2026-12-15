"""Content extraction, near-duplicate detection, chunking and BM25.

The extractor is a readability-style heuristic: score candidate containers by
text density and punctuation, subtract link density and boilerplate class
names, then take the winner. It is not a full Readability port, but it handles
the long tail of newsrooms, blogs, docs and arXiv HTML without a browser.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from dataclasses import dataclass, field

from bs4 import BeautifulSoup

from .models import Passage

BLOCK_TAGS = ["p", "h1", "h2", "h3", "h4", "h5", "h6", "li", "blockquote",
              "pre", "figcaption", "td", "dd"]

DROP_TAGS = ["script", "style", "noscript", "iframe", "svg", "canvas", "form",
             "nav", "footer", "header", "aside", "button", "select", "input",
             "template", "dialog", "menu"]

POSITIVE = re.compile(
    r"(article|content|post|entry|main|body|story|prose|markdown|paper|abstract|"
    r"document|text|blog|page)", re.I)
NEGATIVE = re.compile(
    r"(comment|sidebar|footer|header|nav|menu|share|social|related|promo|advert|"
    r"banner|cookie|consent|subscribe|newsletter|popup|modal|breadcrumb|toolbar|"
    r"pagination|meta|tags|author-bio|recommend)", re.I)

BOILERPLATE = re.compile(
    r"^(accept (all )?cookies?|cookie (policy|settings)|subscribe to (our )?newsletter|"
    r"sign up for|advertisement|all rights reserved|share this article|"
    r"follow us on|read more:|related articles?|table of contents)$", re.I)

STOPWORDS = {
    "a", "an", "the", "and", "or", "but", "if", "then", "than", "that", "this",
    "these", "those", "is", "are", "was", "were", "be", "been", "being", "to",
    "of", "in", "on", "for", "with", "as", "at", "by", "from", "it", "its",
    "we", "you", "they", "he", "she", "i", "not", "no", "do", "does", "did",
    "have", "has", "had", "will", "would", "can", "could", "should", "may",
    "might", "must", "about", "into", "over", "after", "before", "between",
    "so", "such", "more", "most", "some", "any", "all", "each", "other",
    "which", "who", "whom", "what", "when", "where", "why", "how", "there",
}


@dataclass
class ExtractedPage:
    title: str = ""
    text: str = ""
    byline: str = ""
    published_at: str | None = None
    site_name: str = ""
    excerpt: str = ""
    word_count: int = 0
    content_hash: str = ""
    language: str = ""
    ok: bool = False
    notes: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------- #
# extraction
# --------------------------------------------------------------------------- #
def extract_page(html_text: str, url: str = "") -> ExtractedPage:
    if not html_text or not html_text.strip():
        return ExtractedPage(notes=["empty body"])

    try:
        soup = BeautifulSoup(html_text, "html.parser")
    except Exception as exc:  # noqa: BLE001
        return ExtractedPage(notes=[f"parse error: {exc}"])

    title = _meta(soup, "og:title") or _meta(soup, "twitter:title") or _text_of(soup.title)
    site_name = _meta(soup, "og:site_name")
    byline = (_meta(soup, "author") or _attr(soup, {"name": "author"})
              or _text_of(soup.select_one("[rel=author], .byline, .author-name")))
    published = (_meta(soup, "article:published_time")
                 or _meta(soup, "datePublished")
                 or _attr(soup, {"property": "article:published_time"})
                 or _text_of(soup.select_one("time[datetime]"), attr="datetime"))
    language = (soup.html.get("lang") if soup.html else "") or ""

    published = published or _jsonld_published(soup)

    for tag in soup(DROP_TAGS):
        tag.decompose()

    for node in list(soup.find_all(True)):
        if getattr(node, "parent", None) is None:
            continue
        if not getattr(node, "attrs", None):
            continue
        marker = f"{node.get('class', '')} {node.get('id', '')}"
        if NEGATIVE.search(marker) and len(node.get_text(" ", strip=True)) < 1200:
            node.decompose()

    root = _best_container(soup) or soup.body or soup
    blocks = _blocks(root)

    if not blocks:
        blocks = _blocks(soup.body or soup)

    text = "\n\n".join(blocks)
    text = _clean_text(text)

    if len(text) < 220:
        fallback = _clean_text(soup.get_text("\n", strip=True))
        if len(fallback) > len(text):
            text = fallback
            notes = ["heuristic fallback to full body"]
        else:
            notes = []
    else:
        notes = []

    word_count = len(text.split())
    excerpt = " ".join(text.split())[:320]
    return ExtractedPage(
        title=_clean(title)[:300],
        text=text,
        byline=_clean(byline)[:160],
        published_at=published or None,
        site_name=_clean(site_name)[:120],
        excerpt=excerpt,
        word_count=word_count,
        content_hash=content_hash(text),
        language=language[:12],
        ok=word_count >= 40 and len(text) >= 200,
        notes=notes,
    )


def _best_container(soup: BeautifulSoup):
    candidates = []
    for selector in ("article", "main", "[role=main]", "[itemprop=articleBody]"):
        candidates.extend(soup.select(selector))

    scored: list[tuple[float, object]] = []
    for node in soup.find_all(["article", "main", "section", "div"]):
        text = node.get_text(" ", strip=True)
        if len(text) < 200:
            continue
        link_text = sum(len(a.get_text(" ", strip=True)) for a in node.find_all("a"))
        link_density = link_text / max(1, len(text))
        paragraphs = len(node.find_all("p"))
        punctuation = text.count(".") + text.count(",") + text.count("!")
        marker = f"{node.get('class', '')} {node.get('id', '')}"
        score = (
            min(len(text), 20_000) * 0.01
            + paragraphs * 8
            + min(punctuation, 400) * 0.5
            - link_density * 400
        )
        if POSITIVE.search(marker):
            score += 60
        if NEGATIVE.search(marker):
            score -= 120
        if getattr(node, "name", "") == "article":
            score += 40
        scored.append((score, node))

    for node in candidates:
        text = node.get_text(" ", strip=True)
        if len(text) > 400:
            scored.append((len(text) * 0.02 + 50, node))

    if not scored:
        return None
    scored.sort(key=lambda item: item[0], reverse=True)
    return scored[0][1]


def _blocks(root) -> list[str]:
    blocks: list[str] = []
    for node in root.find_all(BLOCK_TAGS):
        if node.find_parent(["pre", "blockquote"]) is not None and node.name != "pre":
            continue
        text = _clean(node.get_text(" ", strip=True))
        if not text or BOILERPLATE.match(text):
            continue
        if len(text) < 24 and node.name not in {"h1", "h2", "h3"}:
            continue
        blocks.append(text)
    return blocks


def _clean_text(text: str) -> str:
    lines: list[str] = []
    seen: set[str] = set()
    for raw in text.split("\n"):
        line = " ".join(raw.split())
        if not line:
            continue
        if BOILERPLATE.match(line):
            continue
        key = line.lower()
        if key in seen:
            continue
        seen.add(key)
        lines.append(line)
    return "\n\n".join(lines)


def _meta(soup: BeautifulSoup, key: str) -> str:
    node = soup.find("meta", attrs={"property": key}) or soup.find("meta", attrs={"name": key})
    if node and node.get("content"):
        return str(node["content"])
    return ""


def _attr(soup: BeautifulSoup, attrs: dict) -> str:
    node = soup.find("meta", attrs=attrs) or soup.find(attrs=attrs)
    if node and node.get("content"):
        return str(node["content"])
    return ""


def _text_of(node, attr: str | None = None) -> str:
    if node is None:
        return ""
    if attr:
        return str(node.get(attr) or "")
    return node.get_text(" ", strip=True)


def _jsonld_published(soup: BeautifulSoup) -> str:
    for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
        raw = script.string or script.get_text()
        if not raw:
            continue
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            continue
        stack = [data]
        while stack:
            item = stack.pop()
            if isinstance(item, dict):
                value = item.get("datePublished") or item.get("dateCreated")
                if isinstance(value, str) and value:
                    return value
                stack.extend(item.values())
            elif isinstance(item, list):
                stack.extend(item)
    return ""


def _clean(value: str) -> str:
    return " ".join((value or "").split())


def content_hash(text: str) -> str:
    normalized = " ".join(text.lower().split())
    return hashlib.sha1(normalized.encode("utf-8", "ignore")).hexdigest()[:16]


# --------------------------------------------------------------------------- #
# simhash
# --------------------------------------------------------------------------- #
def simhash(text: str) -> int:
    tokens = tokenize(text)
    if not tokens:
        return 0
    weights = Counter(tokens)
    vector = [0] * 64
    for token, weight in weights.items():
        digest = int(hashlib.blake2b(token.encode(), digest_size=8).hexdigest(), 16)
        for bit in range(64):
            vector[bit] += weight if (digest >> bit) & 1 else -weight
    result = 0
    for bit in range(64):
        if vector[bit] > 0:
            result |= 1 << bit
    return result


def hamming(left: int, right: int) -> int:
    return bin(left ^ right).count("1")


# --------------------------------------------------------------------------- #
# tokenization / BM25
# --------------------------------------------------------------------------- #
_TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9'\-]+")


def stem(token: str) -> str:
    for suffix in ("ization", "ational", "fulness", "ousness", "iveness", "ingly",
                   "edly", "ments", "ment", "ness", "tion", "sion", "ical", "ings",
                   "ing", "ies", "ied", "ers", "er", "ed", "es", "s"):
        if len(token) > len(suffix) + 3 and token.endswith(suffix):
            return token[: -len(suffix)]
    return token


def tokenize(text: str, *, keep_stopwords: bool = False) -> list[str]:
    tokens = _TOKEN_RE.findall((text or "").lower())
    if keep_stopwords:
        return tokens
    return [stem(tok) for tok in tokens if tok not in STOPWORDS and len(tok) > 1]


class BM25:
    def __init__(self, documents: list[str], k1: float = 1.4, b: float = 0.75):
        self.k1 = k1
        self.b = b
        self.docs = [tokenize(doc) for doc in documents]
        self.lengths = [len(doc) for doc in self.docs]
        self.avgdl = (sum(self.lengths) / len(self.lengths)) if self.lengths else 0.0
        self.freqs = [Counter(doc) for doc in self.docs]
        self.df: Counter[str] = Counter()
        for freq in self.freqs:
            self.df.update(freq.keys())
        self.n = len(self.docs)

    def scores(self, query: str) -> list[float]:
        tokens = tokenize(query)
        if not tokens or not self.n:
            return [0.0] * self.n
        scores = [0.0] * self.n
        for token in set(tokens):
            df = self.df.get(token, 0)
            if df == 0:
                continue
            idf = __import__("math").log(1 + (self.n - df + 0.5) / (df + 0.5))
            for index, freq in enumerate(self.freqs):
                tf = freq.get(token, 0)
                if not tf:
                    continue
                denom = tf + self.k1 * (1 - self.b + self.b * self.lengths[index] / max(1e-9, self.avgdl))
                scores[index] += idf * (tf * (self.k1 + 1)) / denom
        return scores


# --------------------------------------------------------------------------- #
# chunking
# --------------------------------------------------------------------------- #
_SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(])")


def chunk_text(text: str, *, source_id: str, max_chars: int = 780,
               overlap: int = 140, max_chunks: int = 24) -> list[Passage]:
    text = " ".join((text or "").split())
    if len(text) < 80:
        return []
    if len(text) <= max_chars:
        return [Passage(id=f"{source_id}-p1", source_id=source_id, ordinal=1, text=text)]

    sentences = _SENTENCE.split(text)
    passages: list[Passage] = []
    current = ""

    for sentence in sentences:
        if len(sentence) > max_chars:
            for index in range(0, len(sentence), max_chars - overlap):
                piece = sentence[index:index + max_chars]
                if current:
                    passages.append(_passage(source_id, len(passages) + 1, current))
                    current = ""
                passages.append(_passage(source_id, len(passages) + 1, piece))
            continue

        candidate = f"{current} {sentence}".strip()
        if len(candidate) > max_chars and current:
            passages.append(_passage(source_id, len(passages) + 1, current))
            tail = current[-overlap:] if overlap else ""
            current = f"{tail} {sentence}".strip()
        else:
            current = candidate
        if len(passages) >= max_chunks:
            break

    if current and len(passages) < max_chunks:
        passages.append(_passage(source_id, len(passages) + 1, current))

    return passages


def _passage(source_id: str, ordinal: int, text: str) -> Passage:
    return Passage(id=f"{source_id}-p{ordinal}", source_id=source_id, ordinal=ordinal,
                   text=" ".join(text.split()))


def dedupe_passages(passages: list[Passage], threshold: int = 3) -> list[Passage]:
    kept: list[Passage] = []
    hashes: list[int] = []
    for passage in passages:
        signature = simhash(passage.text)
        if any(hamming(signature, other) <= threshold for other in hashes):
            continue
        hashes.append(signature)
        kept.append(passage)
    return kept


def archive_snapshot_url(url: str, when_iso: str) -> str:
    """Wayback Machine snapshot URL for a retrieval timestamp (best-effort)."""
    digits = "".join(ch for ch in (when_iso or "") if ch.isdigit())
    stamp = digits[:14].ljust(14, "0") if digits else "20260101000000"
    return f"https://web.archive.org/web/{stamp}/{url}"
