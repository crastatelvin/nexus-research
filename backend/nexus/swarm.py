"""Swarm execution layer: parallel ReAct researcher agents over a shared blackboard.

Design (hybrid, deliberate):
- A *supervisor* (the classic SCOUT stage) owns the deterministic spine:
  plan → fan-out search → fetch → dedupe. That spine always runs.
- *Swarm workers* then fan out — one per sub-question — each running a true
  ReAct loop (Thought → Action → Observation) with real tools:
  ``search`` (aggregator), ``fetch`` (page retrieval), ``retrieve`` (hybrid
  index over everything fetched so far), ``finish`` (handoff to supervisor).
- Workers share a *blackboard*: every source a worker fetches is appended to
  the run's source pool immediately, so peers benefit and the deterministic
  VERIFIER still checks every quote downstream. The swarm accelerates
  discovery; it never bypasses verification.
- Worker failure is isolated: a crashed worker emits ``agent_finished`` with
  an error and the run continues on the spine's results.

Demo mode emits the same event shapes (``agent_spawned`` / ``swarm_step`` /
``agent_handoff`` / ``agent_finished``) from the deterministic corpus, so the
UI swarm panel is exercised end-to-end offline.
"""
from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Literal

from pydantic import BaseModel

from .crawl import chunk_text
from .llm import BudgetExceededError
from .rag import HybridIndex
from .search import SearchHit, canonicalize_url

logger = logging.getLogger("nexus.swarm")

_DEPTH_WORKERS = {"quick": 1, "standard": 3, "deep": 5, "exhaustive": 8}
_DEPTH_STEPS = {"quick": 2, "standard": 4, "deep": 5, "exhaustive": 6}

FetchHits = Callable[[list[SearchHit]], Awaitable[tuple[list, dict]]]


class ReActStep(BaseModel):
    """One Thought/Action pair emitted by a swarm worker."""

    thought: str = ""
    action: Literal["search", "fetch", "retrieve", "finish"] = "finish"
    query: str = ""
    url: str = ""
    summary: str = ""


@dataclass
class WorkerResult:
    worker: str
    objective: str
    steps: int = 0
    finished: bool = False
    summary: str = ""
    error: str = ""
    queries_used: list[str] = field(default_factory=list)
    sources_added: list[str] = field(default_factory=list)


def swarm_enabled(ctx) -> bool:
    # Per-run choice (composer/MCP/CLI) wins; "" inherits the server setting.
    per_run = getattr(getattr(ctx, "options", None), "agent_style", "") or ""
    style = per_run or getattr(ctx.settings, "agent_style", "swarm") or "swarm"
    return style.lower() == "swarm"


def worker_count(ctx) -> int:
    raw = str(getattr(ctx.settings, "swarm_agents", "auto") or "auto").strip().lower()
    if raw.isdigit():
        wanted = int(raw)
    else:
        wanted = _DEPTH_WORKERS.get(ctx.profile.name, 3)
    objectives = len(ctx.sub_questions) or 1
    return max(1, min(10, wanted, objectives))


def step_limit(ctx) -> int:
    depth_steps = _DEPTH_STEPS.get(ctx.profile.name, 4)
    configured = int(getattr(ctx.settings, "swarm_max_steps", 5) or 5)
    return max(1, min(depth_steps, configured)) if configured else depth_steps


class _Blackboard:
    """Thread-safe-ish shared evidence pool (single event loop)."""

    def __init__(self, ctx):
        self.ctx = ctx
        self.lock = asyncio.Lock()
        self.pool: dict[str, SearchHit] = {}
        self._reserved = 0

    async def reserve_id(self) -> str:
        async with self.lock:
            self._reserved += 1
            return f"S{len(self.ctx.sources) + self._reserved}"

    def known_urls(self) -> set[str]:
        return {canonicalize_url(s.url) for s in self.ctx.sources}

    async def add_sources(self, sources: list, texts: dict) -> list[str]:
        added: list[str] = []
        async with self.lock:
            for source in sources:
                if source.id in self.ctx.source_texts:
                    continue
                self.ctx.sources.append(source)
                self.ctx.source_texts[source.id] = texts.get(source.id, "")
                added.append(source.id)
        return added


def _retrieval_index(ctx):
    sources = {s.id: s for s in ctx.sources}
    passages = []
    for source_id, text in ctx.source_texts.items():
        passages.extend(chunk_text(
            text, source_id=source_id,
            max_chars=ctx.settings.passage_chars, overlap=ctx.settings.passage_overlap,
        ))
    return HybridIndex(passages, sources) if passages else None


async def _run_worker(
    ctx, board: _Blackboard, worker: str, objective: str,
    fetch_hits: FetchHits, budget: int,
) -> WorkerResult:
    result = WorkerResult(worker=worker, objective=objective)
    settings = ctx.settings
    limits = step_limit(ctx)
    transcript: list[str] = []
    local_hits: dict[str, SearchHit] = {}

    await ctx.emit("agent_spawned", worker, "running",
                   f"{worker} spawned: {objective[:80]}",
                   {"worker": worker, "objective": objective, "supervisor": "SCOUT"})

    system = (
        "You are a swarm researcher agent. You work autonomously on ONE sub-question "
        "of a larger research run, sharing evidence with peer agents via a blackboard. "
        "Use the ReAct loop: think briefly, then either search the web tiers, fetch a "
        "result URL you have seen, retrieve passages from already-fetched sources, or "
        "finish with a handoff summary for your supervisor. Prefer primary sources. "
        "Do not repeat a query that already returned nothing useful."
    )

    try:
        for step in range(1, limits + 1):
            ctx.check()
            known = ", ".join(sorted({s.domain for s in ctx.sources})[:12])
            prompt = (
                f"Main question: {ctx.question}\n"
                f"Your sub-question: {objective}\n"
                f"Sources already on the blackboard ({len(ctx.sources)}): {known or 'none'}\n"
                f"Step {step}/{limits}.\n\n"
                "Transcript so far:\n"
                + ("\n".join(transcript) if transcript else "(nothing yet)")
                + "\n\nChoose the next action. action=finish when your sub-question is "
                "covered or when no useful tool call remains; put a 1-2 sentence handoff "
                "in summary."
            )
            decision: ReActStep = await ctx.llm.generate_json(
                schema=ReActStep, prompt=prompt, system=system,
                agent=worker, run_id=ctx.run_id, temperature=0.15,
                max_tokens=420, budget=budget, cache_ttl=0,
            )
            result.steps = step
            action = decision.action or "finish"
            detail = decision.query or decision.url or decision.summary or ""
            observation = ""

            if action == "search" and decision.query.strip():
                query = decision.query.strip()[:200]
                result.queries_used.append(query)
                ctx.metrics.search_queries += 1
                hits, engines = await ctx.search.search([query], ctx.options, ctx.profile)
                ctx.engines_used.update(engines)
                fresh = []
                for hit in hits:
                    key = canonicalize_url(hit.url)
                    if key and key not in board.pool and key not in board.known_urls():
                        board.pool[key] = hit
                        local_hits[hit.url] = hit
                        fresh.append(hit)
                observation = (
                    f"{len(fresh)} new result(s) from {', '.join(engines) or 'engines'}: "
                    + "; ".join(f"{h.domain} — {h.title[:70]}" for h in fresh[:4])
                ) or "No new results."
            elif action == "fetch" and decision.url.strip():
                url = decision.url.strip()
                hit = local_hits.get(url)
                if hit is None:
                    observation = "URL not in your search results yet — search first, then fetch."
                else:
                    hit.extra["source_id"] = await board.reserve_id()
                    sources, texts = await fetch_hits([hit])
                    added = await board.add_sources(sources, texts)
                    if added:
                        result.sources_added.extend(added)
                        observation = (
                            f"Fetched {sources[0].domain} as {added[0]} "
                            f"({sources[0].word_count} words): {sources[0].excerpt[:220]}"
                        )
                    else:
                        observation = f"{hit.domain} was a near-duplicate or unreadable; skipped."
            elif action == "retrieve":
                index = _retrieval_index(ctx)
                if index is None:
                    observation = "No fetched text to retrieve from yet."
                else:
                    found = index.search(decision.query or objective, k=3)
                    observation = " · ".join(
                        f"[{r.passage.source_id}] {r.passage.text[:180]}" for r in found
                    ) or "No relevant passages yet."
            else:
                action = "finish"

            transcript.append(
                f"Step {step}: thought={decision.thought[:200]} action={action} "
                f"detail={detail[:160]} -> {observation[:400]}"
            )
            await ctx.emit("swarm_step", worker, "running",
                           f"{worker} · {action}: {detail[:80]}",
                           {"worker": worker, "step": step, "thought": decision.thought[:300],
                            "action": action, "detail": detail[:200],
                            "observation": observation[:400]})

            if action == "finish":
                result.finished = True
                result.summary = decision.summary or decision.thought
                break

        if not result.finished:
            result.summary = "Step budget exhausted; handing partial evidence to supervisor."
            await ctx.emit("swarm_step", worker, "running",
                           f"{worker} · finish: step budget exhausted",
                           {"worker": worker, "step": result.steps, "thought": "",
                            "action": "finish", "detail": "", "observation": ""})

        await ctx.emit("agent_handoff", worker, "complete",
                       f"{worker} → SCOUT: {result.summary[:120]}",
                       {"worker": worker, "to": "SCOUT", "summary": result.summary[:400],
                        "sources_added": result.sources_added})
        await ctx.emit("agent_finished", worker, "complete",
                       f"{worker} finished in {result.steps} step(s), "
                       f"+{len(result.sources_added)} source(s).",
                       {"worker": worker, "steps": result.steps,
                        "sources_added": result.sources_added,
                        "queries": result.queries_used})
    except BudgetExceededError:
        ctx.budget_exhausted = True
        result.error = "token budget exhausted"
        ctx.warn(f"{worker} stopped: token budget exhausted.")
        await ctx.emit("agent_finished", worker, "error",
                       f"{worker} stopped (budget).",
                       {"worker": worker, "steps": result.steps, "error": result.error})
    except Exception as exc:  # noqa: BLE001 - worker isolation is the point
        from .agents import RunCancelled, RunTimeout
        if isinstance(exc, (RunCancelled, RunTimeout)):
            raise
        result.error = f"{type(exc).__name__}: {exc}"
        logger.warning("[%s] swarm worker %s failed: %s", ctx.run_id, worker, result.error)
        await ctx.emit("agent_finished", worker, "error",
                       f"{worker} failed: {result.error[:120]}",
                       {"worker": worker, "steps": result.steps, "error": result.error[:300]})
    return result


async def run_scout_swarm(ctx, fetch_hits: FetchHits, budget: int) -> list[WorkerResult]:
    """Fan out ReAct workers over the sub-questions; returns per-worker results."""
    count = worker_count(ctx)
    objectives = (ctx.sub_questions or [ctx.question])[:count]
    board = _Blackboard(ctx)
    for source in ctx.sources:
        board.pool[canonicalize_url(source.url)] = SearchHit(
            title=source.title, url=source.url, engine=source.engine,
            tier=source.tier, published_at=source.published_at,
        )

    await ctx.emit("swarm_started", "SCOUT", "running",
                   f"Swarm of {len(objectives)} researcher(s) deployed.",
                   {"workers": len(objectives), "objectives": objectives})
    started = time.monotonic()

    results = await asyncio.gather(*[
        _run_worker(ctx, board, f"SWARM-{i + 1}", objective, fetch_hits, budget)
        for i, objective in enumerate(objectives)
    ], return_exceptions=True)

    cleaned: list[WorkerResult] = []
    for item in results:
        if isinstance(item, BaseException):
            from .agents import RunCancelled, RunTimeout
            if isinstance(item, (RunCancelled, RunTimeout)):
                raise item
            logger.warning("[%s] swarm worker crashed: %s", ctx.run_id, item)
            cleaned.append(WorkerResult(worker="SWARM-?", objective="", error=str(item)))
        else:
            cleaned.append(item)

    added = sum(len(r.sources_added) for r in cleaned)
    ctx.metrics.engines_used = sorted(ctx.engines_used)
    await ctx.emit("swarm_finished", "SCOUT", "complete",
                   f"Swarm complete in {int((time.monotonic() - started) * 1000)}ms · "
                   f"+{added} source(s) from {len(cleaned)} worker(s).",
                   {"workers": len(cleaned), "sources_added": added,
                    "finished": sum(1 for r in cleaned if r.finished)})
    return cleaned


async def demo_swarm_events(ctx) -> list[WorkerResult]:
    """Deterministic swarm trace for demo mode (same event shapes, no LLM)."""
    results: list[WorkerResult] = []
    delay = min(0.4, max(0.0, ctx.settings.demo_event_delay_ms / 1000.0))
    objectives = (ctx.sub_questions or [ctx.question])[:worker_count(ctx)]
    await ctx.emit("swarm_started", "SCOUT", "running",
                   f"Swarm of {len(objectives)} researcher(s) deployed (demo).",
                   {"workers": len(objectives), "objectives": objectives, "demo": True})
    domains = [s.domain for s in ctx.sources]
    for i, objective in enumerate(objectives, start=1):
        worker = f"SWARM-{i}"
        await ctx.emit("agent_spawned", worker, "running",
                       f"{worker} spawned: {objective[:80]}",
                       {"worker": worker, "objective": objective, "supervisor": "SCOUT", "demo": True})
        for step, (action, detail) in enumerate([
            ("retrieve", objective),
            ("search", f"{objective} evidence"),
            ("finish", "Evidence covered; handing off."),
        ], start=1):
            await ctx.emit("swarm_step", worker, "running",
                           f"{worker} · {action}: {detail[:80]}",
                           {"worker": worker, "step": step, "demo": True,
                            "thought": "Demo worker: checking the blackboard before searching.",
                            "action": action, "detail": detail[:200],
                            "observation": f"Blackboard holds {len(domains)} domain(s): {', '.join(domains[:4])}"})
            if delay:
                await asyncio.sleep(delay)
        summary = "Demo handoff: sub-question covered by the synthetic corpus."
        await ctx.emit("agent_handoff", worker, "complete",
                       f"{worker} → SCOUT: {summary}",
                       {"worker": worker, "to": "SCOUT", "summary": summary,
                        "sources_added": [], "demo": True})
        await ctx.emit("agent_finished", worker, "complete",
                       f"{worker} finished in 3 step(s) (demo).",
                       {"worker": worker, "steps": 3, "sources_added": [], "demo": True})
        results.append(WorkerResult(worker=worker, objective=objective, steps=3,
                                    finished=True, summary=summary))
    await ctx.emit("swarm_finished", "SCOUT", "complete",
                   f"Swarm complete (demo) · {len(results)} worker(s).",
                   {"workers": len(results), "sources_added": 0,
                    "finished": len(results), "demo": True})
    return results
