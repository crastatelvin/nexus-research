"""The five-stage research crew.

SCOUT    → plans sub-questions, fans out across search tiers, fetches and ranks
ANALYST  → chunks, indexes, retrieves, extracts cited findings, synthesizes
VERIFIER → deterministic grounding: does the quote exist in the cited source?
CRITIC   → adversarial review, calibrated against the verifier's numbers
SCRIBE   → writes the brief, sanitizes citations, degrades to a structured brief

Every stage degrades rather than explodes. A model timeout costs a section, not
the run; a dead engine costs coverage, not the pipeline.
"""
from __future__ import annotations

import asyncio
import logging
import re
import time
from collections import Counter
from dataclasses import dataclass, field

from .config import DepthProfile, Settings
from .crawl import archive_snapshot_url, chunk_text, dedupe_passages, extract_page, hamming, simhash
from .db import Store
from .demo import DemoEngine
from .events import EventBus
from .llm import BudgetExceededError, LLMRouter
from .models import (
    Citation,
    Claim,
    Critique,
    CritiqueOut,
    ExtractionBatch,
    Finding,
    Metrics,
    Passage,
    QueryPlan,
    Report,
    ReportOut,
    ResearchResult,
    RunOptions,
    Source,
    Synthesis,
    SynthesisOut,
    Verification,
    iso_now,
)
from .net import HttpClient
from .rag import (
    HybridIndex,
    citation_coverage,
    sanitize_citations,
    verify_findings,
)
from .search import SearchAggregator, SearchHit
from .swarm import demo_swarm_events, run_scout_swarm, swarm_enabled

logger = logging.getLogger("nexus.agents")


class RunCancelled(Exception):
    """Raised when a run is cancelled by the operator."""


class RunTimeout(Exception):
    """Raised when the wall-clock deadline is exceeded."""


# --------------------------------------------------------------------------- #
# shared context
# --------------------------------------------------------------------------- #
@dataclass
class ResearchContext:
    run_id: str
    question: str
    options: RunOptions
    mode: str
    profile: DepthProfile
    settings: Settings
    llm: LLMRouter
    http: HttpClient
    search: SearchAggregator
    store: Store
    bus: EventBus
    demo: DemoEngine
    user_id: str | None = None

    started: float = field(default_factory=time.monotonic)
    deadline: float = 0.0
    cancel: asyncio.Event = field(default_factory=asyncio.Event)
    budget_exhausted: bool = False

    sub_questions: list[str] = field(default_factory=list)
    queries: list[str] = field(default_factory=list)
    sources: list[Source] = field(default_factory=list)
    source_texts: dict[str, str] = field(default_factory=dict)
    passages: list[Passage] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    synthesis: Synthesis = field(default_factory=Synthesis)
    verification: Verification = field(default_factory=Verification)
    critique: Critique = field(default_factory=Critique)
    report: Report = field(default_factory=Report)
    metrics: Metrics = field(default_factory=Metrics)
    warnings: list[str] = field(default_factory=list)
    engines_used: set[str] = field(default_factory=set)

    async def emit(self, type: str, agent: str, status: str = "running",
                   message: str = "", data: dict | None = None) -> None:
        await self.bus.publish(self.run_id, type=type, agent=agent, status=status,
                               message=message, data=data)

    def check(self) -> None:
        if self.cancel.is_set():
            raise RunCancelled("Cancelled by operator.")
        if self.deadline and time.monotonic() > self.deadline:
            raise RunTimeout("Research deadline exceeded.")

    def warn(self, message: str) -> None:
        if message not in self.warnings:
            self.warnings.append(message)
            logger.info("[%s] warning: %s", self.run_id, message)

    @property
    def sources_by_id(self) -> dict[str, Source]:
        return {source.id: source for source in self.sources}


def _budget(ctx: ResearchContext) -> int:
    return ctx.profile.token_budget


# --------------------------------------------------------------------------- #
# base agent
# --------------------------------------------------------------------------- #
class Agent:
    name = "AGENT"
    stage = "agent"

    def __init__(self, ctx: ResearchContext):
        self.ctx = ctx

    async def run(self) -> None:
        raise NotImplementedError

    async def progress(self, status: str, message: str, fraction: float | None = None,
                       data: dict | None = None) -> None:
        payload = dict(data or {})
        if fraction is not None:
            payload["fraction"] = round(max(0.0, min(1.0, fraction)), 3)
        await self.ctx.emit("stage_progress", self.name, status, message, payload)


# --------------------------------------------------------------------------- #
# SCOUT
# --------------------------------------------------------------------------- #
class Scout(Agent):
    name = "SCOUT"
    stage = "scout"

    async def run(self) -> None:
        ctx = self.ctx
        await self.progress("planning", "Decomposing the question into sub-questions…", 0.05)

        plan = await self._plan()
        ctx.sub_questions = plan.sub_questions[:6] or [ctx.question]
        ctx.queries = plan.queries[: ctx.profile.queries] or _heuristic_queries(ctx.question)
        await self.progress(
            "planning", f"Planned {len(ctx.queries)} queries across {len(ctx.sub_questions)} sub-questions.",
            0.15, {"queries": ctx.queries, "sub_questions": ctx.sub_questions},
        )

        if ctx.mode == "demo":
            await self._run_demo()
            return

        await self.progress("searching", "Fanning out across search tiers…", 0.25)
        hits, engines = await ctx.search.search(ctx.queries, ctx.options, ctx.profile)
        ctx.metrics.search_queries += len(ctx.queries)
        ctx.metrics.sources_found = len(hits)
        ctx.engines_used.update(engines)
        ctx.metrics.engines_used = sorted(ctx.engines_used)

        if not hits:
            ctx.warn("No search results were returned by any engine.")
            await self.progress("searching", "No results. Check provider keys and network access.", 0.4)
            raise RuntimeError(
                "SCOUT found no sources. Check engine availability, API keys, or try demo mode."
            )

        await self.progress(
            "searching", f"{len(hits)} unique results from {len(engines)} engines.",
            0.35, {"engines": engines, "count": len(hits)},
        )

        selected = _select_with_diversity(hits, ctx.profile.sources,
                                          max_per_domain=3)
        if len({hit.domain for hit in selected}) < ctx.profile.min_domains:
            ctx.warn("Source diversity is below the target for this depth.")

        for index, hit in enumerate(selected, start=1):
            hit.extra["source_id"] = f"S{index}"

        await self.progress("reading", f"Fetching {len(selected)} sources…", 0.4,
                            {"selected": len(selected)})

        sources, texts = await self._fetch_all(selected)
        if not sources:
            raise RuntimeError("SCOUT could not read any source.")

        # Re-index so ids are dense after drops and dedupes.
        sources.sort(key=lambda s: -s.score)
        sources, texts = _reindex(sources, texts)
        ctx.sources = sources
        ctx.source_texts = texts
        ctx.metrics.sources_fetched = sum(1 for s in sources if s.fetched)
        ctx.metrics.sources_found = max(ctx.metrics.sources_found, len(sources))

        readable = sum(1 for s in sources if s.fetched)
        await self.progress(
            "complete", f"{len(sources)} sources kept, {readable} fully read.",
            0.92, {"source_count": len(sources), "readable": readable},
        )

        # Swarm layer: parallel ReAct workers hunt gaps the spine missed.
        # Failures here never hurt the run — spine results already exist.
        if swarm_enabled(ctx) and ctx.llm.available:
            try:
                await self.progress("swarm", "Deploying researcher swarm…", 0.95)
                results = await run_scout_swarm(ctx, self._fetch_all, _budget(ctx))
                added = sum(len(r.sources_added) for r in results)
                if added:
                    ctx.metrics.sources_fetched = sum(1 for s in ctx.sources if s.fetched)
                    ctx.metrics.sources_found = max(ctx.metrics.sources_found, len(ctx.sources))
                    await self.progress(
                        "swarm", f"Swarm added {added} source(s); pool now {len(ctx.sources)}.",
                        0.98, {"swarm_added": added},
                    )
            except (RunCancelled, RunTimeout):
                raise
            except Exception as exc:  # noqa: BLE001 - swarm is an enhancement layer
                ctx.warn(f"Swarm layer failed ({type(exc).__name__}); continuing with spine sources.")
                logger.warning("[%s] swarm failed: %s", ctx.run_id, exc)

        await self.progress(
            "complete", f"{len(ctx.sources)} sources kept, "
            f"{sum(1 for s in ctx.sources if s.fetched)} fully read.",
            1.0, {"source_count": len(ctx.sources),
                  "readable": sum(1 for s in ctx.sources if s.fetched)},
        )

    async def _plan(self) -> QueryPlan:
        ctx = self.ctx
        if ctx.mode == "demo":
            return ctx.demo.plan(ctx.question, ctx.profile)

        system = (
            "You are SCOUT, a research librarian. Decompose the question into orthogonal "
            "sub-questions and produce search queries that surface primary evidence rather "
            "than commentary about the topic. Prefer named entities, technical terms, units "
            "and dates over generic phrasing. Never include the words 'latest developments'."
        )
        prompt = (
            f"Research question: {ctx.question}\n"
            f"Depth: {ctx.options.depth} — up to {ctx.profile.queries} queries.\n"
            f"Available evidence tiers: {', '.join(ctx.options.tiers)}.\n"
            f"Today is {iso_now()[:10]}.\n\n"
            "Return 3–6 sub-questions that together cover the question, and 3–"
            f"{ctx.profile.queries} search queries. Each query should be 3–10 words."
        )
        try:
            plan = await ctx.llm.generate_json(
                schema=QueryPlan, prompt=prompt, system=system, agent=self.name,
                run_id=ctx.run_id, temperature=0.1, max_tokens=420,
                budget=_budget(ctx), cache_ttl=900,
            )
            if plan.queries:
                return plan
        except BudgetExceededError:
            ctx.budget_exhausted = True
            ctx.warn("Token budget reached during planning.")
        except Exception as exc:  # noqa: BLE001
            ctx.warn(f"Query planning fell back to heuristics ({type(exc).__name__}).")

        return QueryPlan(
            sub_questions=[ctx.question],
            queries=_heuristic_queries(ctx.question)[: ctx.profile.queries],
        )

    async def _run_demo(self) -> None:
        ctx = self.ctx
        documents = ctx.demo.documents(ctx.question, ctx.profile)
        hits = ctx.demo.hits(documents)
        await self.progress("searching", f"{len(hits)} synthetic sources (demo mode).", 0.4,
                            {"engines": ["demo"], "count": len(hits), "demo": True})
        sources, texts = ctx.demo.sources(documents)
        ctx.sources = sources
        ctx.source_texts = texts
        ctx.metrics.search_queries += len(ctx.queries)
        ctx.metrics.sources_found = len(sources)
        ctx.metrics.sources_fetched = len(sources)
        ctx.metrics.engines_used = ["demo"]
        ctx.engines_used.add("demo")
        ctx.warn("Demo mode: evidence is synthetic and not from the live web.")
        if swarm_enabled(ctx):
            await demo_swarm_events(ctx)

        for source in sources:
            await ctx.emit("source_fetched", self.name, "complete",
                           f"Read {source.domain} ({source.word_count} words).",
                           _source_payload(source))

    async def _fetch_all(self, hits: list[SearchHit]) -> tuple[list[Source], dict[str, str]]:
        ctx = self.ctx
        semaphore = asyncio.Semaphore(8)
        completed = 0
        total = len(hits)
        lock = asyncio.Lock()

        async def fetch(hit: SearchHit) -> tuple[Source, str] | None:
            nonlocal completed
            async with semaphore:
                ctx.check()
                source_id = hit.extra.get("source_id") or "S0"
                result = await ctx.http.get(hit.url, ttl=ctx.settings.fetch_cache_ttl,
                                            max_bytes=2_500_000)
                page = extract_page(result.text, hit.url) if result.ok and result.is_html else None

                text = ""
                fetched = False
                status = result.status
                if page and page.ok and page.text:
                    text = page.text[:24_000]
                    fetched = True
                elif result.ok and result.text and not result.is_html:
                    text = result.text[:24_000]
                    fetched = True
                elif page and page.text:
                    text = page.text[:12_000]
                if not text:
                    text = hit.snippet

                source = Source(
                    id=source_id,
                    url=hit.url,
                    title=(page.title if page and page.title else hit.title)[:300],
                    domain=hit.domain,
                    snippet=(hit.snippet or (page.excerpt if page else ""))[:400],
                    tier=hit.tier,
                    engine=hit.engine,
                    published_at=(page.published_at if page else None) or hit.published_at,
                    fetched=fetched,
                    status_code=status or None,
                    word_count=len(text.split()),
                    score=hit.score,
                    excerpt=(page.excerpt if page else hit.snippet)[:400],
                    content_hash=(page.content_hash if page else ""),
                    accessed_at=iso_now(),
                    snapshot_url=archive_snapshot_url(hit.url, iso_now()),
                )

                async with lock:
                    completed += 1
                    await self.progress(
                        "reading", f"Read {completed}/{total} · {source.domain}",
                        0.4 + 0.55 * (completed / max(1, total)),
                        {"source_id": source_id, "domain": source.domain,
                         "words": source.word_count, "fetched": fetched},
                    )
                await ctx.emit("source_fetched", self.name,
                               "complete" if fetched else "warning",
                               f"{source.title[:90]} — {source.word_count} words.",
                               _source_payload(source))
                return source, text

        results = await asyncio.gather(*[fetch(hit) for hit in hits], return_exceptions=True)

        sources: list[Source] = []
        texts: dict[str, str] = {}
        signatures: list[tuple[int, str]] = []

        for outcome in results:
            if isinstance(outcome, (Exception, BaseException)) or outcome is None:
                continue
            source, text = outcome
            if not text or len(text.split()) < 12:
                continue
            signature = simhash(text)
            if any(hamming(signature, other) <= 4 for other, _ in signatures):
                await self.ctx.emit("source_skipped", self.name, "info",
                                    f"Skipped near-duplicate: {source.domain}",
                                    {"source_id": source.id, "title": source.title[:120]})
                continue
            signatures.append((signature, source.id))
            sources.append(source)
            texts[source.id] = text

        return sources, texts


# --------------------------------------------------------------------------- #
# ANALYST
# --------------------------------------------------------------------------- #
class Analyst(Agent):
    name = "ANALYST"
    stage = "analyst"

    async def run(self) -> None:
        ctx = self.ctx
        if not ctx.sources:
            raise RuntimeError("ANALYST received no sources.")

        await self.progress("indexing", "Chunking sources and building the retrieval index…", 0.05)
        ctx.passages = self._build_passages()
        ctx.metrics.passages = len(ctx.passages)

        if not ctx.passages:
            raise RuntimeError("No usable passages were extracted from the sources.")

        index = HybridIndex(ctx.passages, ctx.sources_by_id)
        await self.progress(
            "retrieving", f"Indexed {len(ctx.passages)} passages. Retrieving evidence…", 0.15,
            {"passages": len(ctx.passages)},
        )

        if ctx.mode == "demo":
            ctx.findings = ctx.demo.findings(ctx.question, ctx.sources, ctx.source_texts)
            ctx.synthesis = ctx.demo.synthesis(ctx.question)
            ctx.metrics.claims = sum(len(f.claims) for f in ctx.findings)
            await self.progress("complete", f"{len(ctx.findings)} findings (demo).", 1.0)
            return

        findings = await self._extract(index)
        findings = _dedupe_findings(findings)[: ctx.profile.findings]

        if not findings:
            ctx.warn("No cited findings could be extracted; falling back to passage highlights.")
            findings = _passage_fallback(ctx)

        ctx.findings = findings
        ctx.metrics.claims = sum(len(f.claims) for f in findings)
        await self.progress(
            "synthesizing", f"{len(findings)} findings extracted. Comparing across sources…", 0.75,
            {"findings": len(findings)},
        )

        try:
            synthesis = await ctx.llm.generate_json(
                schema=SynthesisOut,
                prompt=self._synthesis_prompt(findings),
                system=(
                    "You are ANALYST. Synthesize only from the supplied findings. "
                    "Consensus requires support from at least two distinct sources. "
                    "Name conflicts precisely. Do not add recommendations."
                ),
                agent=self.name, run_id=ctx.run_id, temperature=0.15,
                max_tokens=800, budget=_budget(ctx),
            )
            ctx.synthesis = Synthesis(
                sub_questions=ctx.sub_questions,
                key_themes=synthesis.key_themes,
                consensus=synthesis.consensus,
                conflicts=synthesis.conflicts,
                gaps=synthesis.gaps,
            )
        except BudgetExceededError:
            ctx.budget_exhausted = True
            ctx.synthesis = _synthesis_fallback(findings, ctx.sub_questions)
        except Exception as exc:  # noqa: BLE001
            ctx.warn(f"Synthesis fell back to heuristics ({type(exc).__name__}).")
            ctx.synthesis = _synthesis_fallback(findings, ctx.sub_questions)

        await self.progress("complete", "Evidence synthesis ready.", 1.0,
                            {"findings": len(findings)})

    def _build_passages(self) -> list[Passage]:
        ctx = self.ctx
        passages: list[Passage] = []
        for source in ctx.sources:
            text = ctx.source_texts.get(source.id, "")
            if not text:
                continue
            chunks = chunk_text(
                text, source_id=source.id,
                max_chars=ctx.settings.passage_chars,
                overlap=ctx.settings.passage_overlap,
                max_chunks=max(4, ctx.profile.passages_per_source * 3),
            )
            passages.extend(dedupe_passages(chunks))
        return passages

    async def _extract(self, index: HybridIndex) -> list[Finding]:
        ctx = self.ctx
        sub_questions = ctx.sub_questions or [ctx.question]
        per_question = max(4, ctx.settings.retrieval_k // max(1, len(sub_questions)) + 3)

        batches: list[tuple[str, list[Passage]]] = []
        seen: set[str] = set()
        for question in sub_questions:
            retrieved = index.search(question, k=per_question, per_source=2)
            unique = []
            for item in retrieved:
                if item.passage.id in seen:
                    continue
                seen.add(item.passage.id)
                unique.append(item.passage)
            if unique:
                for start in range(0, len(unique), 7):
                    batches.append((question, unique[start:start + 7]))

        findings: list[Finding] = []
        counter = 0
        for index_in_batch, (question, passages) in enumerate(batches):
            ctx.check()
            await self.progress(
                "extracting", f"Extracting evidence for “{question[:64]}…”", 
                0.15 + 0.55 * (index_in_batch / max(1, len(batches))),
                {"batch": index_in_batch + 1, "batches": len(batches)},
            )
            try:
                batch = await ctx.llm.generate_json(
                    schema=ExtractionBatch,
                    prompt=self._extract_prompt(question, passages),
                    system=(
                        "You are ANALYST, an evidence extractor. Report only what the passages "
                        "state. Every finding must carry a verbatim quote and the source id of "
                        "the passage it came from. Prefer numbers, named entities, dates and "
                        "mechanisms. Write each statement as a precise, falsifiable claim a "
                        "professional reader can act on; name the population, magnitude and "
                        "direction where the passage allows. Never invent sources or statistics."
                    ),
                    agent=self.name, run_id=ctx.run_id, temperature=0.1,
                    max_tokens=1100, budget=_budget(ctx),
                )
            except BudgetExceededError:
                ctx.budget_exhausted = True
                ctx.warn("Token budget reached during extraction; brief will be partial.")
                break
            except Exception as exc:  # noqa: BLE001
                ctx.warn(f"Extraction batch failed ({type(exc).__name__}); continuing.")
                continue

            allowed = {passage.source_id for passage in passages}
            for item in batch.findings:
                statement = " ".join((item.statement or "").split())
                if len(statement) < 12:
                    continue
                source_id = item.source_id.strip().upper()
                if not source_id.startswith("S"):
                    source_id = f"S{source_id}" if source_id.isdigit() else ""
                if source_id not in allowed:
                    source_id = _infer_source(item.quote, passages) or (sorted(allowed)[0] if allowed else "")
                if not source_id:
                    continue
                counter += 1
                findings.append(Finding(
                    id=f"F{counter}",
                    statement=statement[:400],
                    quote=" ".join((item.quote or "").split())[:600],
                    source_ids=[source_id],
                    confidence=(item.confidence.lower()
                                if item.confidence.lower() in {"high", "medium", "low"}
                                else "medium"),
                ))

        if not findings:
            return []
        return findings

    def _extract_prompt(self, question: str, passages: list[Passage]) -> str:
        blocks = []
        for passage in passages:
            label = f"[{passage.source_id} p{passage.ordinal}]"
            blocks.append(f"{label} {passage.text}")
        return (
            f"Research question: {self.ctx.question}\n"
            f"Sub-question: {question}\n\n"
            "Evidence passages:\n\n" + "\n\n".join(blocks) + "\n\n"
            "Extract at most 6 findings that answer the sub-question. Rules:\n"
            "- statement: one specific sentence; include numbers/entities when present\n"
            "- quote: a verbatim span of 8–40 words copied from one passage\n"
            "- source_id: the S# label of that passage\n"
            "- confidence: high = stated directly, medium = inferred, low = tangential\n"
            "Skip anything the passages do not support. Return an empty list if nothing is relevant."
        )

    def _synthesis_prompt(self, findings: list[Finding]) -> str:
        lines = []
        for finding in findings[:18]:
            source = ",".join(finding.source_ids)
            lines.append(f"- [{source}] {finding.statement}")
        return (
            f"Research question: {self.ctx.question}\n\n"
            "Findings:\n" + "\n".join(lines) + "\n\n"
            "Return:\n"
            "- key_themes: 3–5 mechanisms or patterns\n"
            "- consensus: claims supported by two or more distinct source ids\n"
            "- conflicts: places where sources disagree, with the source ids\n"
            "- gaps: what the evidence does not answer"
        )


# --------------------------------------------------------------------------- #
# VERIFIER
# --------------------------------------------------------------------------- #
class Verifier(Agent):
    name = "VERIFIER"
    stage = "verifier"

    async def run(self) -> None:
        ctx = self.ctx
        await self.progress("verifying", "Checking every quote against its cited source…", 0.2)

        passages_by_source: dict[str, list[Passage]] = {}
        for passage in ctx.passages:
            passages_by_source.setdefault(passage.source_id, []).append(passage)

        ctx.findings, ctx.verification = verify_findings(
            ctx.findings, ctx.sources_by_id, passages_by_source, ctx.source_texts,
        )
        ctx.metrics.claims = ctx.verification.claims_total

        verification = ctx.verification
        if verification.unsupported:
            ctx.warn(
                f"{verification.unsupported}/{verification.claims_total} quotes could not be "
                "located in the cited source."
            )
        if verification.distinct_domains < 3:
            ctx.warn("Evidence spans fewer than three domains.")

        await self.progress(
            "complete",
            f"{verification.supported}/{verification.claims_total} quotes verified · "
            f"{verification.distinct_domains} domains · coverage {verification.coverage:.0%}.",
            1.0,
            {
                "supported": verification.supported,
                "partial": verification.partial,
                "unsupported": verification.unsupported,
                "coverage": verification.coverage,
                "domains": verification.distinct_domains,
            },
        )


# --------------------------------------------------------------------------- #
# CRITIC
# --------------------------------------------------------------------------- #
class Critic(Agent):
    name = "CRITIC"
    stage = "critic"

    async def run(self) -> None:
        ctx = self.ctx
        await self.progress("challenging", "Red-teaming the evidence and reasoning…", 0.2)

        if ctx.mode == "demo":
            ctx.critique = ctx.demo.critique(ctx.question)
            await self.progress("complete", "Adversarial review complete (demo).", 1.0)
            return

        prompt = self._prompt()
        try:
            out = await ctx.llm.generate_json(
                schema=CritiqueOut, prompt=prompt,
                system=(
                    "You are CRITIC, a red-team reviewer. Attack the reasoning, not the prose. "
                    "Look for base-rate neglect, selection and survivorship bias, conflating "
                    "correlation with causation, vendor incentives, stale data, definitional "
                    "drift and overgeneralisation. Be specific: name the finding you doubt."
                ),
                agent=self.name, run_id=ctx.run_id, temperature=0.2,
                max_tokens=900, budget=_budget(ctx),
            )
            critique = Critique(
                logical_flaws=out.logical_flaws,
                missing_perspectives=out.missing_perspectives,
                bias_risks=out.bias_risks,
                overstatements=out.overstatements,
                reliability_concerns=out.reliability_concerns,
                confidence=out.confidence,  # type: ignore[arg-type]
                justification=out.justification,
                verdict=out.verdict,
            )
        except BudgetExceededError:
            ctx.budget_exhausted = True
            critique = _critique_fallback(ctx, "Token budget reached before review.")
        except Exception as exc:  # noqa: BLE001
            ctx.warn(f"Critic fell back to deterministic review ({type(exc).__name__}).")
            critique = _critique_fallback(ctx, "Model review unavailable.")

        ctx.critique = _calibrate(critique, ctx.verification)
        await self.progress(
            "complete", f"Confidence calibrated to {ctx.critique.confidence}.", 1.0,
            {"confidence": ctx.critique.confidence, "verdict": ctx.critique.verdict},
        )

    def _prompt(self) -> str:
        ctx = self.ctx
        lines = []
        for finding in ctx.findings[:14]:
            sources = ",".join(finding.source_ids)
            lines.append(f"- [{sources}] ({finding.confidence}) {finding.statement}")
        v = ctx.verification
        return (
            f"Question: {ctx.question}\n\n"
            "Findings:\n" + "\n".join(lines) + "\n\n"
            f"Synthesis themes: {', '.join(ctx.synthesis.key_themes[:4])}\n"
            f"Conflicts: {'; '.join(ctx.synthesis.conflicts[:3])}\n"
            f"Gaps: {'; '.join(ctx.synthesis.gaps[:3])}\n\n"
            f"Deterministic verification: {v.supported} supported, {v.partial} partial, "
            f"{v.unsupported} unsupported of {v.claims_total} quotes; "
            f"{v.distinct_domains} distinct domains; grounding coverage {v.coverage:.0%}; "
            f"multi-domain support {v.agreement:.0%}.\n\n"
            "Return logical_flaws, missing_perspectives, bias_risks, overstatements, "
            "reliability_concerns, confidence (HIGH/MEDIUM/LOW), justification, verdict."
        )


# --------------------------------------------------------------------------- #
# SCRIBE
# --------------------------------------------------------------------------- #
# --------------------------------------------------------------------------- #
# report styles (audience-specific writing contracts for SCRIBE)
# --------------------------------------------------------------------------- #
STYLE_GUIDES: dict[str, dict[str, str]] = {
    "analytical": {
        "label": "Analytical brief",
        "system": (
            "Write a neutral, measured analytical brief for a decision-maker. "
            "Lead with the answer, then evidence, then uncertainty. Quantify wherever "
            "the sources allow; name magnitudes, dates and custodians precisely."
        ),
        "task": (
            "Structure: a crisp lede in executive_summary, background that frames the "
            "decision, analysis organised by mechanism (what causes what), key_findings "
            "as falsifiable numbered statements, critical_perspectives as the strongest "
            "counter-reading, and recommendations as sequenced next steps."
        ),
    },
    "investigative": {
        "label": "Investigative report",
        "system": (
            "Write as an investigative journalist: nut-graf first, then the record. "
            "Grade the strength of evidence explicitly (established / reported / claimed). "
            "Separate what documents show from what interested parties assert. End with "
            "what would change the conclusion and which records would settle it."
        ),
        "task": (
            "Structure: a nut-graf lede stating the central finding and its confidence, "
            "a record-by-record analysis distinguishing primary documents from commentary, "
            "key_findings graded by certainty, critical_perspectives as the strongest "
            "alternative explanation, recommendations framed as verification steps and "
            "records to obtain, limitations that name missing custodian-held evidence."
        ),
    },
    "rti": {
        "label": "RTI-ready brief",
        "system": (
            "Write a brief that supports a Right-to-Information style request: precise, "
            "custodian-oriented and draft-friendly. Identify which records would exist, "
            "who holds them and in what form, and phrase recommendations as specific "
            "records to request. Stay jurisdiction-neutral; note exemption risk generically "
            "without giving legal advice."
        ),
        "task": (
            "Structure: executive_summary stating what is knowable publicly vs held by "
            "custodians, background on the decision chain, analysis mapping each open "
            "question to the record that answers it, key_findings as established facts, "
            "recommendations as numbered records-to-request (custodian, record, period, "
            "form), limitations noting what only disclosure can resolve."
        ),
    },
    "briefing": {
        "label": "Advocacy briefing",
        "system": (
            "Write a public-interest advocacy brief: problem first, human stakes made "
            "concrete through evidence, then a clear ask. Keep every claim cited and "
            "honest about uncertainty — credibility is the asset. Recommendations are "
            "imperative and sequenced."
        ),
        "task": (
            "Structure: executive_summary that opens on the problem and the cost of "
            "inaction, background, analysis by stake and mechanism, key_findings tied to "
            "who is affected, critical_perspectives addressing the strongest objections "
            "fairly, recommendations as demands/next steps with owners and timeframes, "
            "limitations stated plainly."
        ),
    },
}


def style_guide(ctx: ResearchContext) -> dict[str, str]:
    return STYLE_GUIDES.get(ctx.options.report_style or "analytical", STYLE_GUIDES["analytical"])


class Scribe(Agent):
    name = "SCRIBE"
    stage = "scribe"

    async def run(self) -> None:
        ctx = self.ctx
        await self.progress("writing", "Drafting the brief…", 0.1)

        if ctx.mode == "demo":
            ctx.report = ctx.demo.report(ctx.question, ctx.sources, style=ctx.options.report_style)
            await self.progress("complete", "Brief ready (demo).", 1.0)
            return

        try:
            out = await ctx.llm.generate_json(
                schema=ReportOut, prompt=self._prompt(),
                system=(
                    "You are SCRIBE. Every factual claim must carry an inline citation like [S3]. "
                    "Use only the supplied findings; if the evidence is thin, say so. "
                    "No filler, no invented numbers. Professional register throughout: "
                    "precise nouns, active verbs, numbers with units and dates. "
                    + style_guide(ctx)["system"]
                ),
                agent=self.name, run_id=ctx.run_id, temperature=0.25,
                max_tokens=1800, budget=_budget(ctx),
                cache_ttl=0,
            )
            report = Report(
                title=out.title or f"Research Brief: {ctx.question[:90]}",
                executive_summary=out.executive_summary,
                background=out.background,
                analysis=out.analysis,
                key_findings=out.key_findings,
                critical_perspectives=out.critical_perspectives,
                conclusion=out.conclusion,
                recommendations=out.recommendations,
                limitations=out.limitations,
            )
        except BudgetExceededError:
            ctx.budget_exhausted = True
            report = _report_fallback(ctx, "Token budget reached before the final draft.")
        except Exception as exc:  # noqa: BLE001
            ctx.warn(f"Scribe fell back to a structured brief ({type(exc).__name__}).")
            report = _report_fallback(ctx, f"Model draft unavailable ({type(exc).__name__}).")

        ctx.report = self._finalize(report)
        await self.progress(
            "complete", f"Brief assembled with {len(ctx.report.citations)} citations.", 1.0,
            {"words": len(ctx.report.analysis.split()) + len(ctx.report.executive_summary.split()),
             "citations": len(ctx.report.citations)},
        )

    def _prompt(self) -> str:
        ctx = self.ctx
        sources = "\n".join(
            f"[{s.id}] {s.title} — {s.domain} — {s.url}" for s in ctx.sources
        )
        findings = "\n".join(
            f"[{','.join(f.source_ids)}] ({f.confidence}) {f.statement}"
            + (f" — quote: “{f.quote[:180]}”" if f.quote else "")
            for f in ctx.findings[:18]
        )
        v = ctx.verification
        c = ctx.critique
        return (
            f"Question: {ctx.question}\n\n"
            f"Sources:\n{sources}\n\n"
            f"Findings:\n{findings}\n\n"
            f"Synthesis:\n"
            f"- Themes: {'; '.join(ctx.synthesis.key_themes[:5])}\n"
            f"- Consensus: {'; '.join(ctx.synthesis.consensus[:4])}\n"
            f"- Conflicts: {'; '.join(ctx.synthesis.conflicts[:3])}\n"
            f"- Gaps: {'; '.join(ctx.synthesis.gaps[:3])}\n\n"
            f"Critique:\n"
            f"- Confidence: {c.confidence} — {c.justification}\n"
            f"- Flaws: {'; '.join(c.logical_flaws[:3])}\n"
            f"- Bias: {'; '.join(c.bias_risks[:3])}\n"
            f"- Overstatements: {'; '.join(c.overstatements[:3])}\n\n"
            f"Grounding: {v.supported}/{v.claims_total} quotes verified, "
            f"{v.distinct_domains} domains, coverage {v.coverage:.0%}.\n\n"
            "Write the brief with: title, executive_summary (4–6 sentences), background, "
            "analysis (3–5 paragraphs with mechanisms and numbers), key_findings (5–7 numbered, "
            "each citing [S#]), critical_perspectives, conclusion, recommendations (4–6 actionable), "
            "limitations (2–4). Cite every empirical claim. "
            f"House style ({style_guide(ctx)['label']}): {style_guide(ctx)['task']}"
        )

    def _finalize(self, report: Report) -> Report:
        ctx = self.ctx
        report.style = ctx.options.report_style or "analytical"
        valid = {source.id for source in ctx.sources}

        def clean(text: str) -> str:
            return sanitize_citations(text, valid)

        report.executive_summary = clean(report.executive_summary)
        report.background = clean(report.background)
        report.analysis = clean(report.analysis)
        report.critical_perspectives = clean(report.critical_perspectives)
        report.conclusion = clean(report.conclusion)
        report.key_findings = [clean(item) for item in report.key_findings]
        report.recommendations = [clean(item) for item in report.recommendations]
        report.limitations = [clean(item) for item in report.limitations]

        cited_blob = " ".join([
            report.executive_summary, report.background, report.analysis,
            report.critical_perspectives, report.conclusion,
            *report.key_findings, *report.recommendations,
        ])
        report.citation_coverage = round(citation_coverage(cited_blob, valid), 3)

        report.citations = [
            Citation(
                id=source.id, title=source.title,
                url=source.url, domain=source.domain,
            )
            for source in ctx.sources
        ]

        if not report.title:
            report.title = f"Research Brief: {ctx.question[:90]}"
        if not report.executive_summary:
            report.executive_summary = _summary_from_findings(ctx)
        if report.citation_coverage < 0.2 and ctx.findings:
            ctx.warn("The drafted report cites few sources; verify before use.")
        return report


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def _heuristic_queries(question: str) -> list[str]:
    base = question.rstrip(" ?.")
    return [
        base,
        f"{base} evidence data",
        f"{base} risks limitations",
        f"{base} study findings",
        f"{base} comparison analysis",
        f"{base} 2026",
    ]


def _select_with_diversity(hits: list[SearchHit], limit: int,
                           max_per_domain: int = 3) -> list[SearchHit]:
    selected: list[SearchHit] = []
    counts: Counter[str] = Counter()
    for hit in hits:
        if counts[hit.domain] >= max_per_domain:
            continue
        counts[hit.domain] += 1
        selected.append(hit)
        if len(selected) >= limit:
            break
    return selected


def _reindex(sources: list[Source], texts: dict[str, str]) -> tuple[list[Source], dict[str, str]]:
    reindexed: list[Source] = []
    new_texts: dict[str, str] = {}
    for index, source in enumerate(sources, start=1):
        new_id = f"S{index}"
        old_id = source.id
        source.id = new_id
        reindexed.append(source)
        if old_id in texts:
            new_texts[new_id] = texts[old_id]
    return reindexed, new_texts


def _source_payload(source: Source) -> dict:
    return {
        "id": source.id, "title": source.title, "url": source.url,
        "domain": source.domain, "tier": source.tier, "engine": source.engine,
        "published_at": source.published_at, "fetched": source.fetched,
        "word_count": source.word_count, "score": source.score,
        "snippet": source.snippet[:280],
    }


def _infer_source(quote: str, passages: list[Passage]) -> str:
    from .rag import quote_support
    best_id = ""
    best_score = 0.0
    for passage in passages:
        score, _ = quote_support(quote, passage.text)
        if score > best_score:
            best_score, best_id = score, passage.source_id
    return best_id if best_score >= 0.4 else ""


def _dedupe_findings(findings: list[Finding]) -> list[Finding]:
    kept: list[Finding] = []
    signatures: list[int] = []
    seen: set[str] = set()
    for finding in findings:
        key = re.sub(r"[^a-z0-9]+", "", finding.statement.lower())[:90]
        if key in seen:
            continue
        signature = simhash(finding.statement)
        if any(hamming(signature, other) <= 8 for other in signatures):
            continue
        seen.add(key)
        signatures.append(signature)
        kept.append(finding)
    return kept


def _passage_fallback(ctx: ResearchContext) -> list[Finding]:
    findings: list[Finding] = []
    for index, passage in enumerate(ctx.passages[:10], start=1):
        sentence = re.split(r"(?<=[.!?])\s+", passage.text)[0][:280]
        findings.append(Finding(
            id=f"F{index}", statement=sentence, quote=sentence,
            source_ids=[passage.source_id], confidence="low",
        ))
    return findings


def _synthesis_fallback(findings: list[Finding], sub_questions: list[str]) -> Synthesis:
    domains = Counter()
    for finding in findings:
        for source_id in finding.source_ids:
            domains[source_id] += 1
    themes = [f.statement for f in findings[:5]]
    return Synthesis(
        sub_questions=sub_questions,
        key_themes=themes,
        consensus=[],
        conflicts=[],
        gaps=["Automated synthesis unavailable; themes are extracted verbatim from findings."],
    )


def _critique_fallback(ctx: ResearchContext, reason: str) -> Critique:
    v = ctx.verification
    concerns = list(v.notes)
    if v.coverage < 0.7:
        concerns.append("Grounding coverage is below the threshold for confident claims.")
    if v.unsupported:
        concerns.append(f"{v.unsupported} claim(s) could not be verified against source text.")
    return Critique(
        logical_flaws=["Automated adversarial review unavailable."],
        missing_perspectives=["Perspectives outside the retrieved source set were not assessed."],
        bias_risks=["Retrieval is engine-ranked and may over-represent search-visible sources."],
        overstatements=[],
        reliability_concerns=concerns or [reason],
        confidence="LOW",
        justification=f"{reason} Confidence is capped by the absence of a model review.",
        verdict="Treat findings as provisional until independently reviewed.",
    )


def _calibrate(critique: Critique, verification: Verification) -> Critique:
    rank = {"LOW": 0, "MEDIUM": 1, "HIGH": 2}
    ceiling = "HIGH"
    if verification.coverage < 0.35 or verification.distinct_domains < 2:
        ceiling = "LOW"
    elif verification.coverage < 0.6 or verification.distinct_domains < 3:
        ceiling = "MEDIUM"
    if rank.get(critique.confidence, 1) > rank[ceiling]:
        critique.justification = (
            f"{critique.justification} Calibrated down to {ceiling}: "
            f"grounding coverage {verification.coverage:.0%} across "
            f"{verification.distinct_domains} domains."
        ).strip()
        critique.confidence = ceiling  # type: ignore[assignment]
    if not critique.verdict:
        critique.verdict = {
            "HIGH": "Proceed; evidence is sufficiently grounded.",
            "MEDIUM": "Proceed with a bounded pilot and explicit review gates.",
            "LOW": "Do not act on this brief without independent verification.",
        }[critique.confidence]
    return critique


def _summary_from_findings(ctx: ResearchContext) -> str:
    if not ctx.findings:
        return "No findings were extracted."
    points = "; ".join(
        f"{finding.statement} [{finding.source_ids[0]}]" for finding in ctx.findings[:4]
    )
    return f"Key evidence: {points}."


def _report_fallback(ctx: ResearchContext, reason: str) -> Report:
    sources = ctx.sources
    findings = ctx.findings
    synthesis = ctx.synthesis
    critique = ctx.critique

    key_findings = [
        f"{finding.statement} [{','.join(finding.source_ids)}]" for finding in findings[:7]
    ]
    analysis_parts = []
    if synthesis.key_themes:
        analysis_parts.append("Themes: " + "; ".join(synthesis.key_themes[:5]) + ".")
    if synthesis.consensus:
        analysis_parts.append("Consensus: " + "; ".join(synthesis.consensus[:4]) + ".")
    if synthesis.conflicts:
        analysis_parts.append("Conflicts: " + "; ".join(synthesis.conflicts[:3]) + ".")
    if synthesis.gaps:
        analysis_parts.append("Gaps: " + "; ".join(synthesis.gaps[:3]) + ".")

    style = ctx.options.report_style or "analytical"
    titles = {
        "investigative": "Investigation Brief",
        "rti": "RTI-Ready Brief",
        "briefing": "Public-Interest Briefing",
    }
    recs = {
        "rti": [
            "Request the underlying records for each key finding from their custodians (see Sources).",
            "Ask for the decision file, measurement methodology and cost lines behind headline figures.",
            "Treat unsupported quotes as leads for disclosure, not evidence.",
        ],
        "investigative": [
            "Obtain the primary record behind the highest-impact finding before publishing.",
            "Put the central claim to the affected institutions for response.",
            "Treat unsupported quotes as leads, not evidence.",
        ],
        "briefing": [
            "Verify the highest-impact finding against its primary source before campaigning on it.",
            "Name the owner and deadline for each recommendation.",
            "Re-run with a larger source budget before acting.",
        ],
    }
    conclusion = critique.verdict or "Evidence is insufficient for a firm conclusion."
    if style == "investigative":
        conclusion += " What would change this conclusion: the primary records behind the top findings."
    return Report(
        title=f"{titles.get(style, 'Research Brief')}: {ctx.question[:90]}",
        executive_summary=_summary_from_findings(ctx),
        background=f"Automated draft unavailable ({reason}). This brief is assembled directly "
                   f"from verified findings across {len(sources)} sources.",
        analysis="\n\n".join(analysis_parts) or "No synthesis available.",
        key_findings=key_findings,
        critical_perspectives=critique.justification or "No critique available.",
        conclusion=conclusion,
        recommendations=recs.get(style, [
            "Verify the highest-impact finding against its primary source.",
            "Treat unsupported quotes as leads, not evidence.",
            "Re-run with a larger source budget before acting.",
        ]),
        limitations=[reason, "Generated without a model-written synthesis."],
    )
