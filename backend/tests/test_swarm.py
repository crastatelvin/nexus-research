"""Swarm/ReAct worker tests with scripted fake LLM + fake search/fetch tools."""
from __future__ import annotations

import asyncio

from nexus.config import DEPTH_PROFILES, Settings
from nexus.models import Source
from nexus.search import SearchHit
from nexus.swarm import ReActStep, run_scout_swarm, swarm_enabled, worker_count


class FakeLLM:
    """Scripted ReActBrain: search → fetch → finish, per worker call order."""

    def __init__(self):
        self.calls = 0
        self._scripts = {
            # keyed by objective substring via prompt inspection in tests below
        }

    async def generate_json(self, *, schema, prompt, system="", agent="", run_id=None,
                            temperature=0.2, max_tokens=900, model=None, cache_ttl=0, budget=None):
        self.calls += 1
        lowered = prompt.lower()
        if "your sub-question" in lowered:
            if "(nothing yet)" in lowered:
                return ReActStep(thought="need fresh evidence", action="search",
                                 query="primary study on topic")
            if "action=fetch" in lowered:
                return ReActStep(thought="covered", action="finish", summary="found it")
            return ReActStep(thought="fetch the top hit", action="fetch",
                             url="https://new.example/paper")
        return ReActStep(action="finish", summary="done")


class FakeSearch:
    async def search(self, queries, options, profile):
        await asyncio.sleep(0)
        return ([SearchHit(title="New Paper", url="https://new.example/paper",
                            engine="fake", tier="academic")], ["fake"])


class FakeCtx:
    def __init__(self):
        self.run_id = "run-test"
        self.question = "Does X work?"
        self.sub_questions = ["Does X work?", "Risks of X?"]
        self.options = object()
        self.profile = DEPTH_PROFILES["standard"]
        self.settings = Settings(swarm_agents="auto", swarm_max_steps=5)
        self.llm = FakeLLM()
        self.search = FakeSearch()
        self.sources = [Source(id="S1", url="https://old.example/a", title="Old",
                                domain="old.example", fetched=True)]
        self.source_texts = {"S1": "existing evidence about the topic with some substance here to chunk"}
        self.engines_used = set()
        self.events = []
        self.warnings = []
        self.budget_exhausted = False

        from nexus.models import Metrics
        self.metrics = Metrics()

    async def emit(self, type, agent, status="running", message="", data=None):
        self.events.append({"type": type, "agent": agent, "data": data or {}, "message": message})

    def check(self):
        return None

    def warn(self, message):
        self.warnings.append(message)


async def fake_fetch(hits):
    sources, texts = [], {}
    for hit in hits:
        sid = hit.extra.get("source_id", "SX")
        sources.append(Source(id=sid, url=hit.url, title=hit.title, domain="new.example",
                              fetched=True, excerpt="fresh evidence text"))
        texts[sid] = "fresh evidence text about the topic from the new paper study"
    return sources, texts


def test_swarm_enabled_and_worker_count():
    ctx = FakeCtx()
    assert swarm_enabled(ctx)
    ctx.settings.agent_style = "pipeline"
    assert not swarm_enabled(ctx)
    ctx.settings.agent_style = "swarm"
    assert worker_count(ctx) == 2  # capped by sub-questions


def test_react_worker_searches_fetches_and_hands_off():
    ctx = FakeCtx()
    results = asyncio.run(run_scout_swarm(ctx, fake_fetch, 100_000))
    assert len(results) == 2
    assert all(r.finished for r in results)
    assert all(r.summary for r in results)
    # both workers fetched the same URL -> blackboard dedupe via ctx.source_texts keeps uniques per id reservation;
    # at minimum the pool grew beyond the seed source
    assert len(ctx.sources) >= 2
    types = [e["type"] for e in ctx.events]
    assert "agent_spawned" in types and "swarm_step" in types
    assert "agent_handoff" in types and "agent_finished" in types and "swarm_finished" in types
    steps = [e for e in ctx.events if e["type"] == "swarm_step"]
    assert {e["data"]["action"] for e in steps} >= {"search", "fetch", "finish"}
