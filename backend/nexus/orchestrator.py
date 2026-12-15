"""Pipeline orchestration: ordering, budgets, deadlines, cancellation, receipts."""
from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass

from .agents import (
    Agent,
    Analyst,
    Critic,
    ResearchContext,
    RunCancelled,
    RunTimeout,
    Scout,
    Scribe,
    Verifier,
)
from .config import Settings
from .db import Store
from .demo import DemoEngine
from .events import EventBus
from .llm import LLMRouter
from .models import (
    Metrics,
    ResearchResult,
    RunOptions,
    StageMetric,
    iso_now,
)
from .net import HttpClient
from .search import SearchAggregator

logger = logging.getLogger("nexus.orchestrator")


@dataclass(frozen=True)
class Stage:
    name: str
    weight: float
    agent: type[Agent]
    fatal: bool = False


STAGES = [
    Stage("scout", 0.30, Scout, fatal=True),
    Stage("analyst", 0.30, Analyst),
    Stage("verifier", 0.08, Verifier),
    Stage("critic", 0.12, Critic),
    Stage("scribe", 0.20, Scribe),
]


class Orchestrator:
    def __init__(self, *, settings: Settings, store: Store, bus: EventBus,
                 http: HttpClient, llm: LLMRouter, search: SearchAggregator,
                 demo: DemoEngine):
        self.settings = settings
        self.store = store
        self.bus = bus
        self.http = http
        self.llm = llm
        self.search = search
        self.demo = demo
        self.active: dict[str, ResearchContext] = {}
        self._tasks: dict[str, asyncio.Task] = {}
        self._pending: list[tuple] = []

    # -- lifecycle --------------------------------------------------------- #
    @property
    def pending_count(self) -> int:
        return len(self._pending)

    def spawn(self, run_id: str, question: str, options: RunOptions,
              mode: str, user_id: str | None = None) -> str:
        """Start now if a slot is free, else queue (FIFO). Returns 'running'|'queued'."""
        if len(self._tasks) >= max(1, self.settings.max_concurrent_runs):
            self._pending.append((run_id, question, options, mode, user_id))
            return "queued"
        self._start(run_id, question, options, mode, user_id)
        return "running"

    def _start(self, run_id: str, question: str, options: RunOptions, mode: str,
               user_id: str | None = None) -> None:
        task = asyncio.create_task(
            self._run(run_id, question, options, mode, user_id), name=f"nexus-run-{run_id}"
        )
        self._tasks[run_id] = task
        task.add_done_callback(lambda _task: self._on_done(run_id))

    def _on_done(self, run_id: str) -> None:
        self._tasks.pop(run_id, None)
        limit = max(1, self.settings.max_concurrent_runs)
        while self._pending and len(self._tasks) < limit:
            nxt = self._pending.pop(0)
            self._start(*nxt)

    def dequeue(self, run_id: str) -> bool:
        """Remove a queued (not yet started) run. True if it was queued."""
        for index, item in enumerate(self._pending):
            if item[0] == run_id:
                self._pending.pop(index)
                return True
        return False

    async def resume_queued(self) -> int:
        """Re-spawn runs left in 'queued' by a previous process. Returns count."""
        queued = await self.store.list_runs(limit=100, status="queued")
        resumed = 0
        for summary in queued:
            envelope = await self.store.get_run(summary.run_id)
            if envelope is None:
                continue
            self.spawn(envelope.run_id, envelope.question, envelope.options, envelope.mode,
                       user_id=envelope.user_id)
            resumed += 1
        return resumed

    def cancel(self, run_id: str) -> bool:
        if self.dequeue(run_id):
            return True
        context = self.active.get(run_id)
        if context is None:
            return False
        context.cancel.set()
        return True

    async def shutdown(self) -> None:
        self._pending.clear()
        for context in self.active.values():
            context.cancel.set()
        for task in list(self._tasks.values()):
            task.cancel()
        if self._tasks:
            await asyncio.gather(*self._tasks.values(), return_exceptions=True)

    # -- pipeline ---------------------------------------------------------- #
    async def _run(self, run_id: str, question: str, options: RunOptions, mode: str,
                   user_id: str | None = None) -> None:
        from .llm import CURRENT_USER
        CURRENT_USER.set(user_id)
        profile = self.settings.profile(options.depth)
        context = ResearchContext(
            run_id=run_id, question=question, options=options, mode=mode,
            profile=profile, settings=self.settings, llm=self.llm, http=self.http,
            search=self.search, store=self.store, bus=self.bus, demo=self.demo,
            user_id=user_id,
            deadline=time.monotonic() + profile.deadline_seconds,
            metrics=Metrics(),
        )
        self.active[run_id] = context
        started = time.monotonic()

        try:
            await self.store.mark_running(run_id)
            await self.bus.publish(
                run_id, type="run_started", agent="NEXUS", status="running",
                message=f"NEXUS started a {mode} run at {options.depth} depth.",
                data={"mode": mode, "depth": options.depth, "question": question,
                      "providers": [p.name for p in self.settings.providers]},
            )

            progress = 0.0
            for stage in STAGES:
                context.check()
                if await self.store.cancel_requested(run_id):
                    raise RunCancelled("Cancelled by operator.")

                await self.bus.publish(
                    run_id, type="stage_started", agent=stage.agent.name, status="running",
                    message=f"{stage.agent.name} started.", data={"stage": stage.name},
                )
                stage_started = time.monotonic()
                stage_started_at = iso_now()
                ledger_before = self.llm.ledger.get(run_id)
                tokens_in_before = ledger_before.tokens_in
                tokens_out_before = ledger_before.tokens_out

                error: str | None = None
                try:
                    await stage.agent(context).run()
                except (RunCancelled, RunTimeout):
                    raise
                except Exception as exc:  # noqa: BLE001
                    error = f"{type(exc).__name__}: {exc}"
                    logger.exception("[%s] stage %s failed", run_id, stage.name)
                    context.warn(f"{stage.agent.name} failed: {error}")
                    if stage.fatal:
                        raise RuntimeError(f"{stage.agent.name} could not complete: {error}") from exc

                ledger_after = self.llm.ledger.get(run_id)
                metric = StageMetric(
                    stage=stage.name,
                    status="error" if error else "complete",
                    started_at=stage_started_at,
                    ended_at=iso_now(),
                    duration_ms=int((time.monotonic() - stage_started) * 1000),
                    tokens_in=ledger_after.tokens_in - tokens_in_before,
                    tokens_out=ledger_after.tokens_out - tokens_out_before,
                    detail={
                        "sources": len(context.sources),
                        "passages": len(context.passages),
                        "findings": len(context.findings),
                        "claims": context.metrics.claims,
                        **({"error": error} if error else {}),
                    },
                )
                context.metrics.stages.append(metric)

                progress = min(1.0, progress + stage.weight)
                await self.store.set_progress(run_id, progress, stage.name)
                await self.bus.publish(
                    run_id, type="stage_completed" if not error else "stage_failed",
                    agent=stage.agent.name, status="complete" if not error else "error",
                    message=(f"{stage.agent.name} finished in {metric.duration_ms}ms."
                             if not error else f"{stage.agent.name} failed; continuing degraded."),
                    data={
                        "stage": stage.name, "duration_ms": metric.duration_ms,
                        "tokens_in": metric.tokens_in, "tokens_out": metric.tokens_out,
                        "progress": round(progress, 3), "error": error,
                    },
                )
                await self.store.set_progress(run_id, progress, stage.name)

            result = self._assemble(context, started)
            await self.store.set_result(run_id, result)
            await self.store.set_progress(run_id, 1.0, "complete")
            await self.bus.publish(
                run_id, type="complete", agent="NEXUS", status="complete",
                message=(
                    f"Brief complete · {result.metrics.tokens_total} tokens · "
                    f"{len(result.sources)} sources · {result.critique.confidence} confidence."
                ),
                data={"confidence": result.critique.confidence,
                      "tokens_total": result.metrics.tokens_total,
                      "sources": len(result.sources)},
            )

        except RunCancelled as exc:
            logger.info("[%s] cancelled: %s", run_id, exc)
            await self.store.set_error(run_id, "Cancelled by operator.", cancelled=True)
            await self.bus.publish(
                run_id, type="cancelled", agent="NEXUS", status="cancelled",
                message="Run cancelled.", data={"reason": str(exc)},
            )
        except RunTimeout as exc:
            await self._finalize_partial(run_id, context, started, str(exc))
        except asyncio.CancelledError:
            await self.store.set_error(run_id, "Cancelled by shutdown.", cancelled=True)
            await self.bus.publish(
                run_id, type="cancelled", agent="NEXUS", status="cancelled",
                message="Run cancelled by server shutdown.",
            )
            raise
        except Exception as exc:  # noqa: BLE001
            logger.exception("[%s] run failed", run_id)
            await self.store.set_error(run_id, f"{type(exc).__name__}: {exc}")
            await self.bus.publish(
                run_id, type="error", agent="NEXUS", status="error",
                message=str(exc)[:400], data={"error": f"{type(exc).__name__}: {exc}"},
            )
        finally:
            self.active.pop(run_id, None)
            self.llm.ledger.drop(run_id)

    async def _finalize_partial(self, run_id: str, context: ResearchContext,
                                started: float, reason: str) -> None:
        if not context.findings:
            await self.store.set_error(run_id, reason)
            await self.bus.publish(
                run_id, type="error", agent="NEXUS", status="error", message=reason,
            )
            return
        context.warn(f"{reason} Returning a partial brief.")
        result = self._assemble(context, started)
        await self.store.set_result(run_id, result)
        await self.bus.publish(
            run_id, type="complete", agent="NEXUS", status="complete",
            message=f"Partial brief completed after deadline · {len(result.sources)} sources.",
            data={"partial": True, "confidence": result.critique.confidence},
        )

    # -- assembly ---------------------------------------------------------- #
    def _assemble(self, context: ResearchContext, started: float) -> ResearchResult:
        ledger = self.llm.ledger.get(context.run_id)
        metrics = context.metrics
        if not context.report.title and not context.report.executive_summary:
            from .agents import _report_fallback
            context.report = _report_fallback(context, "Run ended before the scribe stage.")
        metrics.tokens_in = ledger.tokens_in
        metrics.tokens_out = ledger.tokens_out
        metrics.tokens_total = ledger.total
        metrics.llm_calls = ledger.calls
        metrics.llm_failures = ledger.failures
        metrics.cache_hits = ledger.cache_hits
        metrics.wall_ms = int((time.monotonic() - started) * 1000)
        metrics.sources_found = max(metrics.sources_found, len(context.sources))
        metrics.sources_fetched = len([s for s in context.sources if s.fetched])
        metrics.passages = len(context.passages)
        metrics.claims = context.verification.claims_total

        return ResearchResult(
            run_id=context.run_id,
            question=context.question,
            options=context.options,
            mode=context.mode,  # type: ignore[arg-type]
            sub_questions=context.sub_questions,
            sources=context.sources,
            findings=context.findings,
            synthesis=context.synthesis,
            verification=context.verification,
            critique=context.critique,
            report=context.report,
            metrics=metrics,
            warnings=context.warnings,
        )
