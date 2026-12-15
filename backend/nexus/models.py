"""Wire models and LLM output schemas.

Two families live here:

* API models (``Source``, ``Finding``, ``ResearchResult`` ...) — the contract the
  frontend consumes. Stable, versioned by the ``/api`` prefix.
* LLM schemas (``QueryPlan``, ``ExtractionBatch`` ...) — deliberately loose and
  coercive. Models hallucinate shapes; the parser repairs what it can and the
  agent layer degrades gracefully instead of 500-ing a run.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

Depth = Literal["quick", "standard", "deep", "exhaustive"]
RunMode = Literal["auto", "live", "demo"]
ResolvedMode = Literal["live", "demo"]
RunStatus = Literal["queued", "running", "complete", "error", "cancelled"]
Tier = Literal["surface", "academic", "code", "community", "onion"]
StageName = Literal["scout", "analyst", "verifier", "critic", "scribe"]
Confidence = Literal["high", "medium", "low"]


def utcnow() -> datetime:
    return datetime.now(tz=timezone.utc)


def iso_now() -> str:
    return utcnow().isoformat()


# --------------------------------------------------------------------------- #
# coercion helpers — LLMs are shape-shifters
# --------------------------------------------------------------------------- #
def as_text(value: Any, limit: int = 0) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        text = value
    elif isinstance(value, (int, float, bool)):
        text = str(value)
    elif isinstance(value, list):
        text = " ".join(as_text(item) for item in value if item is not None)
    elif isinstance(value, dict):
        for key in ("text", "statement", "summary", "description", "value", "content"):
            if key in value:
                return as_text(value[key], limit)
        text = json.dumps(value, ensure_ascii=False)
    else:
        text = str(value)
    text = " ".join(text.split())
    return text[:limit] if limit else text


def as_list(value: Any, max_items: int = 40) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        parts = [p.strip(" -•\t") for p in value.split("\n") if p.strip()]
        items = parts if len(parts) > 1 else ([value.strip()] if value.strip() else [])
    elif isinstance(value, list):
        items = []
        for item in value:
            if isinstance(item, dict):
                extracted = ""
                for key in ("text", "statement", "finding", "theme", "point", "summary",
                            "description", "name", "value", "content"):
                    if item.get(key):
                        extracted = as_text(item[key])
                        break
                items.append(extracted or as_text(item))
            else:
                items.append(as_text(item))
    elif isinstance(value, dict):
        items = [as_text(v) for v in value.values()]
    else:
        items = [as_text(value)]
    cleaned = [item for item in items if item]
    return cleaned[:max_items]


def _coerce_fields(model: type[BaseModel], value: Any, list_fields: set[str],
                   text_fields: set[str]) -> Any:
    if not isinstance(value, dict):
        return value
    out = dict(value)
    for name in list_fields:
        if name in out:
            out[name] = as_list(out[name])
    for name in text_fields:
        if name in out:
            out[name] = as_text(out[name])
    return out


# --------------------------------------------------------------------------- #
# request / run
# --------------------------------------------------------------------------- #
class RunOptions(BaseModel):
    depth: Depth = "standard"
    mode: RunMode = "auto"
    tiers: list[Tier] = Field(default_factory=lambda: ["surface", "academic", "community"])
    engines: list[str] = Field(default_factory=list)
    include_domains: list[str] = Field(default_factory=list)
    exclude_domains: list[str] = Field(default_factory=list)
    max_sources: int | None = Field(default=None, ge=1, le=40)
    recency_days: int | None = Field(default=None, ge=1, le=3650)
    safe_search: bool = True
    language: str = "en"
    report_style: Literal["analytical", "investigative", "rti", "briefing"] = "analytical"
    agent_style: str = ""  # "" inherits server setting; or "swarm" | "pipeline"
    incognito: bool = False

    @field_validator("tiers")
    @classmethod
    def _tiers(cls, value: list[str]) -> list[str]:
        seen: list[str] = []
        for item in value:
            item = str(item).strip().lower()
            if item in {"surface", "academic", "code", "community", "onion"} and item not in seen:
                seen.append(item)
        return seen or ["surface", "academic", "community"]

    @field_validator("engines", "include_domains", "exclude_domains")
    @classmethod
    def _clean_list(cls, value: list[str]) -> list[str]:
        out: list[str] = []
        for item in value:
            item = str(item).strip().lower()
            if item and item not in out:
                out.append(item)
        return out


class ResearchRequest(BaseModel):
    question: str = Field(..., min_length=3, max_length=600)
    depth: Depth = "standard"
    mode: RunMode = "auto"
    tiers: list[str] | None = None
    engines: list[str] | None = None
    report_style: str | None = None
    agent_style: str | None = None
    incognito: bool = False
    options: RunOptions | None = None

    @field_validator("question")
    @classmethod
    def _question(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if len(cleaned) < 3:
            raise ValueError("Question is too short.")
        return cleaned

    def resolved_options(self) -> RunOptions:
        merged = (self.options.model_dump() if self.options else RunOptions().model_dump())
        merged["depth"] = self.depth
        merged["mode"] = self.mode
        if self.tiers:
            merged["tiers"] = self.tiers
        if self.engines:
            merged["engines"] = self.engines
        if self.report_style in {"analytical", "investigative", "rti", "briefing"}:
            merged["report_style"] = self.report_style
        if self.agent_style in {"swarm", "pipeline"}:
            merged["agent_style"] = self.agent_style
        if self.incognito:
            merged["incognito"] = True
        return RunOptions.model_validate(merged)


# --------------------------------------------------------------------------- #
# evidence
# --------------------------------------------------------------------------- #
class Source(BaseModel):
    id: str
    url: str
    title: str
    domain: str
    snippet: str = ""
    tier: str = "surface"
    engine: str = ""
    published_at: str | None = None
    fetched: bool = False
    status_code: int | None = None
    word_count: int = 0
    score: float = 0.0
    excerpt: str = ""
    content_hash: str = ""
    accessed_at: str | None = None
    snapshot_url: str | None = None


class Passage(BaseModel):
    id: str
    source_id: str
    ordinal: int
    text: str
    score: float = 0.0


class Claim(BaseModel):
    id: str
    statement: str
    quote: str = ""
    source_ids: list[str] = Field(default_factory=list)
    verdict: Literal["supported", "partial", "unsupported", "contradicted"] = "unsupported"
    support: float = 0.0
    note: str = ""
    char_start: int | None = None
    char_end: int | None = None


class Finding(BaseModel):
    id: str
    statement: str
    detail: str = ""
    quote: str = ""
    source_ids: list[str] = Field(default_factory=list)
    confidence: Confidence = "medium"
    claims: list[Claim] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)


class Synthesis(BaseModel):
    sub_questions: list[str] = Field(default_factory=list)
    key_themes: list[str] = Field(default_factory=list)
    consensus: list[str] = Field(default_factory=list)
    conflicts: list[str] = Field(default_factory=list)
    gaps: list[str] = Field(default_factory=list)


class Verification(BaseModel):
    claims_total: int = 0
    supported: int = 0
    partial: int = 0
    unsupported: int = 0
    coverage: float = 0.0
    distinct_domains: int = 0
    sources_read: int = 0
    avg_source_words: int = 0
    agreement: float = 0.0
    notes: list[str] = Field(default_factory=list)


class Critique(BaseModel):
    logical_flaws: list[str] = Field(default_factory=list)
    missing_perspectives: list[str] = Field(default_factory=list)
    bias_risks: list[str] = Field(default_factory=list)
    overstatements: list[str] = Field(default_factory=list)
    reliability_concerns: list[str] = Field(default_factory=list)
    confidence: Literal["HIGH", "MEDIUM", "LOW"] = "MEDIUM"
    justification: str = ""
    verdict: str = ""


class Citation(BaseModel):
    id: str
    title: str
    url: str
    domain: str


class Report(BaseModel):
    title: str = ""
    executive_summary: str = ""
    background: str = ""
    analysis: str = ""
    key_findings: list[str] = Field(default_factory=list)
    critical_perspectives: str = ""
    conclusion: str = ""
    recommendations: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    citations: list[Citation] = Field(default_factory=list)
    style: str = ""
    citation_coverage: float = 0.0


# --------------------------------------------------------------------------- #
# metrics
# --------------------------------------------------------------------------- #
class StageMetric(BaseModel):
    stage: str
    status: str = "pending"
    started_at: str | None = None
    ended_at: str | None = None
    duration_ms: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    detail: dict[str, Any] = Field(default_factory=dict)


class Metrics(BaseModel):
    tokens_in: int = 0
    tokens_out: int = 0
    tokens_total: int = 0
    llm_calls: int = 0
    llm_failures: int = 0
    cache_hits: int = 0
    search_queries: int = 0
    engines_used: list[str] = Field(default_factory=list)
    sources_found: int = 0
    sources_fetched: int = 0
    passages: int = 0
    claims: int = 0
    wall_ms: int = 0
    stages: list[StageMetric] = Field(default_factory=list)


class ResearchResult(BaseModel):
    run_id: str
    question: str
    options: RunOptions
    mode: ResolvedMode
    sub_questions: list[str] = Field(default_factory=list)
    sources: list[Source] = Field(default_factory=list)
    findings: list[Finding] = Field(default_factory=list)
    synthesis: Synthesis = Field(default_factory=Synthesis)
    verification: Verification = Field(default_factory=Verification)
    critique: Critique = Field(default_factory=Critique)
    report: Report = Field(default_factory=Report)
    metrics: Metrics = Field(default_factory=Metrics)
    warnings: list[str] = Field(default_factory=list)


class RunEnvelope(BaseModel):
    run_id: str
    question: str
    options: RunOptions
    status: RunStatus
    mode: ResolvedMode
    progress: float = 0.0
    stage: str | None = None
    created_at: datetime
    updated_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None
    error: str | None = None
    result: ResearchResult | None = None
    user_id: str | None = None
    project: str | None = None
    parent_run_id: str | None = None
    incognito: bool = False
    incognito: bool = False


class RunSummary(BaseModel):
    run_id: str
    question: str
    status: RunStatus
    mode: ResolvedMode
    depth: Depth
    progress: float = 0.0
    created_at: datetime
    completed_at: datetime | None = None
    error: str | None = None
    tokens_total: int = 0
    source_count: int = 0
    confidence: str | None = None
    user_id: str | None = None
    project: str | None = None
    parent_run_id: str | None = None
    incognito: bool = False


class StartResponse(BaseModel):
    run_id: str
    status: RunStatus


# --------------------------------------------------------------------------- #
# events
# --------------------------------------------------------------------------- #
class AgentEvent(BaseModel):
    run_id: str
    seq: int = 0
    ts: str = Field(default_factory=iso_now)
    type: str
    agent: str = "NEXUS"
    status: str = "running"
    message: str = ""
    data: dict[str, Any] | None = None


# --------------------------------------------------------------------------- #
# LLM output schemas (loose on purpose)
# --------------------------------------------------------------------------- #
class QueryPlan(BaseModel):
    sub_questions: list[str] = Field(default_factory=list)
    queries: list[str] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _coerce(cls, value: Any) -> Any:
        return _coerce_fields(cls, value, {"sub_questions", "queries"}, set())


class ExtractedFinding(BaseModel):
    statement: str = ""
    quote: str = ""
    source_id: str = ""
    confidence: str = "medium"

    @model_validator(mode="before")
    @classmethod
    def _coerce(cls, value: Any) -> Any:
        if isinstance(value, str):
            return {"statement": value}
        return _coerce_fields(cls, value, set(), {"statement", "quote", "source_id"})


class ExtractionBatch(BaseModel):
    findings: list[ExtractedFinding] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _coerce(cls, value: Any) -> Any:
        if isinstance(value, list):
            return {"findings": value}
        if isinstance(value, dict) and "findings" not in value:
            for key in ("results", "extractions", "items"):
                if key in value:
                    return {"findings": value[key]}
        return value


class SynthesisOut(BaseModel):
    key_themes: list[str] = Field(default_factory=list)
    consensus: list[str] = Field(default_factory=list)
    conflicts: list[str] = Field(default_factory=list)
    gaps: list[str] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _coerce(cls, value: Any) -> Any:
        return _coerce_fields(cls, value,
                              {"key_themes", "consensus", "conflicts", "gaps"}, set())


class CritiqueOut(BaseModel):
    logical_flaws: list[str] = Field(default_factory=list)
    missing_perspectives: list[str] = Field(default_factory=list)
    bias_risks: list[str] = Field(default_factory=list)
    overstatements: list[str] = Field(default_factory=list)
    reliability_concerns: list[str] = Field(default_factory=list)
    confidence: str = "MEDIUM"
    justification: str = ""
    verdict: str = ""

    @model_validator(mode="before")
    @classmethod
    def _coerce(cls, value: Any) -> Any:
        value = _coerce_fields(
            cls, value,
            {"logical_flaws", "missing_perspectives", "bias_risks", "overstatements",
             "reliability_concerns"},
            {"confidence", "justification", "verdict"},
        )
        if isinstance(value, dict):
            conf = str(value.get("confidence", "MEDIUM")).upper()
            value["confidence"] = conf if conf in {"HIGH", "MEDIUM", "LOW"} else "MEDIUM"
        return value


class ReportOut(BaseModel):
    title: str = ""
    executive_summary: str = ""
    background: str = ""
    analysis: str = ""
    key_findings: list[str] = Field(default_factory=list)
    critical_perspectives: str = ""
    conclusion: str = ""
    recommendations: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _coerce(cls, value: Any) -> Any:
        return _coerce_fields(
            cls, value,
            {"key_findings", "recommendations", "limitations"},
            {"title", "executive_summary", "background", "analysis",
             "critical_perspectives", "conclusion"},
        )
