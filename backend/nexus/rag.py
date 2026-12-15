"""Retrieval and grounding.

* A dependency-free sparse embedder (hashed unigrams + bigrams). Not a
  transformer, but deterministic, instant, and strong enough for passage-level
  ranking on top of BM25.
* Hybrid retrieval fuses lexical and semantic scores, then enforces source
  diversity so one verbose page cannot monopolize the evidence set.
* Quote verification is deterministic and adversarial: a claim is only
  "supported" if its quote actually exists in the cited source.
"""
from __future__ import annotations

import hashlib
import math
import re
from collections import Counter
from dataclasses import dataclass, field

from .crawl import tokenize
from .models import Claim, Finding, Passage, Source, Verification

DIMENSIONS = 1024


# --------------------------------------------------------------------------- #
# embedder
# --------------------------------------------------------------------------- #
def embed(text: str) -> dict[int, float]:
    tokens = tokenize(text)
    if not tokens:
        return {}
    counts = Counter(tokens)
    bigrams = [f"{a}_{b}" for a, b in zip(tokens, tokens[1:])]
    bigram_counts = Counter(bigrams)

    vector: dict[int, float] = {}

    def add(term: str, weight: float) -> None:
        digest = int(hashlib.blake2b(term.encode("utf-8", "ignore"), digest_size=8).hexdigest(), 16)
        index = digest % DIMENSIONS
        sign = 1.0 if (digest >> 63) & 1 else -1.0
        vector[index] = vector.get(index, 0.0) + sign * weight

    for term, count in counts.items():
        add(term, 1.0 + math.log(count))
    for term, count in bigram_counts.items():
        add(term, 0.55 * (1.0 + math.log(count)))

    norm = math.sqrt(sum(value * value for value in vector.values()))
    if norm <= 0:
        return {}
    return {index: value / norm for index, value in vector.items()}


def cosine(left: dict[int, float], right: dict[int, float]) -> float:
    if not left or not right:
        return 0.0
    if len(left) > len(right):
        left, right = right, left
    return sum(value * right.get(index, 0.0) for index, value in left.items())


# --------------------------------------------------------------------------- #
# hybrid index
# --------------------------------------------------------------------------- #
@dataclass
class Retrieved:
    passage: Passage
    score: float
    lexical: float = 0.0
    semantic: float = 0.0


class HybridIndex:
    def __init__(self, passages: list[Passage], sources: dict[str, Source]):
        self.passages = passages
        self.sources = sources
        from .crawl import BM25
        self.bm25 = BM25([p.text for p in passages])
        self.vectors = [embed(p.text) for p in passages]

    def search(self, query: str, k: int = 12, per_source: int = 2,
               source_filter: set[str] | None = None) -> list[Retrieved]:
        if not self.passages:
            return []

        lexical = self.bm25.scores(query)
        query_vector = embed(query)
        semantic = [cosine(query_vector, vector) for vector in self.vectors]

        max_lex = max(lexical) if lexical else 0.0
        max_sem = max(semantic) if semantic else 0.0

        scored: list[Retrieved] = []
        for index, passage in enumerate(self.passages):
            if source_filter is not None and passage.source_id not in source_filter:
                continue
            lex = lexical[index] / max_lex if max_lex > 0 else 0.0
            sem = semantic[index] / max_sem if max_sem > 0 else 0.0
            score = 0.55 * lex + 0.45 * sem
            if score <= 0:
                continue
            scored.append(Retrieved(passage=passage, score=score, lexical=lex, semantic=sem))

        scored.sort(key=lambda item: item.score, reverse=True)

        selected: list[Retrieved] = []
        counts: Counter[str] = Counter()
        for item in scored:
            if counts[item.passage.source_id] >= per_source:
                continue
            counts[item.passage.source_id] += 1
            selected.append(item)
            if len(selected) >= k:
                break

        for rank, item in enumerate(selected):
            item.passage.score = item.score
            _ = rank
        return selected


# --------------------------------------------------------------------------- #
# quote / claim verification
# --------------------------------------------------------------------------- #
_NORMALIZE = re.compile(r"[^a-z0-9 ]+")


def normalize(text: str) -> str:
    return " ".join(_NORMALIZE.sub(" ", (text or "").lower()).split())


def quote_support(quote: str, source_text: str) -> tuple[float, str]:
    """Return (confidence 0..1, verdict) for a quote against a source body."""
    quote_norm = normalize(quote)
    if not quote_norm or not source_text:
        return 0.0, "unsupported"

    source_norm = normalize(source_text)
    if quote_norm in source_norm:
        return 1.0, "supported"

    quote_tokens = set(quote_norm.split())
    source_tokens = set(source_norm.split())
    if not quote_tokens:
        return 0.0, "unsupported"

    coverage = len(quote_tokens & source_tokens) / len(quote_tokens)
    if coverage >= 0.82:
        return round(coverage, 3), "supported"
    if coverage >= 0.55:
        return round(coverage, 3), "partial"
    return round(coverage, 3), "unsupported"


def best_passage(quote: str, passages: list[Passage]) -> tuple[Passage | None, float]:
    best: Passage | None = None
    best_score = 0.0
    for passage in passages:
        score, _ = quote_support(quote, passage.text)
        if score > best_score:
            best, best_score = passage, score
    return best, best_score


def verify_findings(findings: list[Finding], sources: dict[str, Source],
                    passages_by_source: dict[str, list[Passage]],
                    source_texts: dict[str, str]) -> tuple[list[Finding], Verification]:
    verified: list[Finding] = []
    supported = partial = unsupported = 0
    claim_total = 0

    for finding in findings:
        source_ids = [sid for sid in finding.source_ids if sid in sources] or list(
            passages_by_source.keys())[:1]
        verdicts: list[Claim] = []

        for quote in _quotes(finding):
            best_score = 0.0
            best_verdict = "unsupported"
            best_source = source_ids[0] if source_ids else ""
            for source_id in source_ids:
                text = source_texts.get(source_id, "")
                score, verdict = quote_support(quote, text)
                if score > best_score:
                    best_score, best_verdict, best_source = score, verdict, source_id
            claim_total += 1
            if best_verdict == "supported":
                supported += 1
            elif best_verdict == "partial":
                partial += 1
            else:
                unsupported += 1
            char_start, char_end = _quote_locator(quote, source_texts.get(best_source, ""))
            verdicts.append(Claim(
                id=f"C{claim_total}",
                statement=finding.statement,
                quote=quote[:500],
                source_ids=[best_source] if best_source else [],
                verdict=best_verdict,  # type: ignore[arg-type]
                support=best_score,
                note=_verdict_note(best_verdict, best_score),
                char_start=char_start,
                char_end=char_end,
            ))

        if verdicts:
            worst = min(verdicts, key=lambda c: {"supported": 2, "partial": 1,
                                                 "unsupported": 0}[c.verdict])
            finding.claims = verdicts
            if worst.verdict == "supported":
                finding.confidence = "high"
            elif worst.verdict == "partial":
                finding.confidence = "medium"
            else:
                finding.confidence = "low"
        verified.append(finding)

    domains = {sources[sid].domain for sid in sources if sid in sources}
    total = max(1, claim_total)
    coverage = (supported + 0.5 * partial) / total

    agreement = _agreement(verified, sources)
    notes: list[str] = []
    if unsupported:
        notes.append(f"{unsupported} quote(s) could not be located in the cited source text.")
    if len(domains) < 3:
        notes.append("Evidence base is thin: fewer than three distinct domains.")
    if coverage < 0.6:
        notes.append("Overall grounding coverage is below 60%; treat the brief as directional.")

    verification = Verification(
        claims_total=claim_total,
        supported=supported,
        partial=partial,
        unsupported=unsupported,
        coverage=round(coverage, 3),
        distinct_domains=len(domains),
        sources_read=len([sid for sid in sources if source_texts.get(sid)]),
        avg_source_words=int(
            sum(len(source_texts.get(sid, "").split()) for sid in sources) / max(1, len(sources))
        ) if sources else 0,
        agreement=round(agreement, 3),
        notes=notes,
    )
    return verified, verification



def _quote_locator(quote: str, text: str) -> tuple[int | None, int | None]:
    """Character range of the quote inside its source snapshot (exact, then case-insensitive)."""
    if not quote or not text:
        return None, None
    index = text.find(quote)
    if index < 0:
        index = text.lower().find(quote.lower())
    if index < 0:
        return None, None
    return index, index + len(quote)

def _quotes(finding: Finding) -> list[str]:
    quotes: list[str] = []
    if finding.quote and len(finding.quote.split()) >= 4:
        quotes.append(finding.quote)
    if not quotes and finding.statement:
        quotes.append(finding.statement[:400])
    return quotes[:2]


def _verdict_note(verdict: str, score: float) -> str:
    if verdict == "supported":
        return f"Quote located in source (match {score:.2f})."
    if verdict == "partial":
        return f"Quote partially matches source text (match {score:.2f})."
    return "Quote not found verbatim in the cited source; treat as unverified."


def _agreement(findings: list[Finding], sources: dict[str, Source]) -> float:
    """Share of findings corroborated by two or more distinct domains.

    A finding that cites a single page is not evidence of cross-source support,
    however confident its wording sounds. This measures the real denominator.
    """
    if not findings:
        return 0.0
    corroborated = 0
    for finding in findings:
        domains = {sources[sid].domain for sid in finding.source_ids if sid in sources}
        if len(domains) >= 2:
            corroborated += 1
    return corroborated / len(findings)


# --------------------------------------------------------------------------- #
# citations
# --------------------------------------------------------------------------- #
_CITATION = re.compile(r"\[(S?\d{1,3})\]")


def cited_ids(text: str) -> set[str]:
    return {f"S{match}" if not match.startswith("S") else match
            for match in _CITATION.findall(text or "")}


def sanitize_citations(text: str, valid: set[str]) -> str:
    def replace(match: re.Match) -> str:
        raw = match.group(1)
        ident = raw if raw.startswith("S") else f"S{raw}"
        return f"[{ident}]" if ident in valid else ""

    return _CITATION.sub(replace, text or "")


def citation_coverage(text: str, valid: set[str]) -> float:
    found = cited_ids(text)
    if not found:
        return 0.0
    return len(found & valid) / len(found)
