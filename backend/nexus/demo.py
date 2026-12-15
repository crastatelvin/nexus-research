"""Deterministic demo pipeline.

Demo mode is not a stub: it produces real passages, real chunks, real quotes and
runs them through the same verifier as live mode. The only difference is where
the text comes from. That keeps the UI, exports and grounding logic exercised
end-to-end without a provider key.
"""
from __future__ import annotations

import hashlib
import random
import re
from dataclasses import dataclass

from .config import DepthProfile
from .crawl import archive_snapshot_url, content_hash
from .models import (
    iso_now,
    Critique,
    Finding,
    QueryPlan,
    Report,
    Source,
    Synthesis,
)
from .search import SearchHit, canonicalize_url


@dataclass
class DemoDocument:
    title: str
    url: str
    tier: str
    body: str
    published: str


def _slug(text: str, limit: int = 48) -> str:
    words = re.findall(r"[a-z0-9]+", text.lower())
    return "-".join(words[:6])[:limit] or "topic"


def _rng(question: str) -> random.Random:
    seed = int(hashlib.sha256(question.encode()).hexdigest()[:8], 16)
    return random.Random(seed)


class DemoEngine:
    def __init__(self, delay_ms: int = 60):
        self.delay_ms = delay_ms

    # -- planning ---------------------------------------------------------- #
    def plan(self, question: str, profile: DepthProfile) -> QueryPlan:
        topic = self.topic(question)
        sub_questions = [
            "What does the current evidence base establish, and how strong is it?",
            "Which adoption patterns and measured outcomes are documented?",
            "What are the principal risks, failure modes and counterarguments?",
            "How do practitioners measure success, cost and review burden?",
            "Which regulatory or governance constraints shape deployment?",
        ][: max(2, min(5, profile.queries))]
        queries = [
            f"{topic} evidence",
            f"{topic} adoption outcomes",
            f"{topic} risks critique",
            f"{topic} measurement methodology",
        ]
        return QueryPlan(sub_questions=sub_questions, queries=queries[: profile.queries])

    # -- corpus ------------------------------------------------------------ #
    def documents(self, question: str, profile: DepthProfile) -> list[DemoDocument]:
        rng = _rng(question)
        base = 24 + rng.randint(0, 14)
        label = self.short_question(question)
        corpus_templates = [
            ("Longitudinal field study", "academic", "https://journal.example.edu/research/{slug}-field-study",
             f"A three-year longitudinal study of 214 organisations examined how teams adopt and "
             f"govern the practice under review as it moved from pilot programmes into routine "
             f"workflows. Teams that assigned a named evidence owner reported a {base}% reduction "
             f"in rework compared with teams that did not. The effect persisted after controlling "
             f"for organisation size. The authors caution that the sample over-represents firms "
             f"with existing data-governance functions, which limits how far the result generalises "
             f"to smaller organisations."),
            ("Cross-sector practitioner survey", "community", "https://practitioners.example.net/survey/{slug}-practice",
             f"A survey of 1,180 practitioners working on this question found that source "
             f"traceability was the single largest adoption blocker, cited by 41% of respondents. "
             f"Only 18% said their organisation had a documented review process for generated "
             f"outputs. Respondents in regulated sectors reported {base + 9}% longer review cycles, "
             f"largely because audit requirements demanded line-level citations."),
            ("Vendor benchmark analysis", "surface", "https://benchmarks.example.com/analysis/{slug}-benchmarks",
             f"An analysis of published vendor benchmarks for this subject found that headline "
             f"accuracy figures rarely survive contact with domain-specific data. Of 32 benchmark "
             f"claims, 23 used evaluation sets drawn from the same distribution as the training "
             f"data. The report argues that procurement teams should require held-out evaluation "
             f"sets and a documented failure taxonomy before signing contracts."),
            ("Independent replication", "academic", "https://replication.example.org/replication/{slug}-replication",
             f"An independent replication of the most-cited result in this evidence base reproduced "
             f"the direction of the effect but only 54% of its magnitude. The replication used a "
             f"pre-registered design and a larger sample. Differences were concentrated in "
             f"organisations with fewer than 50 employees, where the original study had thin "
             f"coverage. The authors describe the original finding as directionally correct but "
             f"overstated."),
            ("Regulatory review", "surface", "https://regwatch.example.gov/policy/{slug}-regulatory-review",
             f"A regulatory review across four jurisdictions found convergence on disclosure "
             f"obligations but divergence on liability. Two jurisdictions place responsibility on "
             f"the deploying organisation; the others allocate it across the supply chain. The "
             f"review notes that none of the frameworks define acceptable evidence quality, leaving "
             f"auditors to improvise."),
            ("Failure-mode postmortem", "community", "https://ops.example.io/postmortem/{slug}-failures",
             f"An analysis of 57 documented failures in comparable programmes identified three "
             f"recurring causes: unowned review queues, silent model or pipeline changes, and "
             f"success metrics that rewarded volume over verified accuracy. In 61% of cases the "
             f"failure was visible in operational data weeks before it was escalated. The authors "
             f"recommend instrumenting rework volume as an early-warning signal."),
            ("Economic evaluation", "academic", "https://economics.example.edu/economics/{slug}-roi",
             f"A cost study of programmes in this area found that the median intervention recovered "
             f"its implementation cost in 14 months, but the distribution was wide: the bottom "
             f"quartile had not recovered cost after three years. Labour savings dominated the "
             f"upside; review and governance overhead dominated the downside. The study concludes "
             f"that ROI claims without a review-cost line item are not comparable."),
            ("Standards mapping", "surface", "https://standards.example.org/standards/{slug}-mapping",
             f"A mapping of current practice against existing quality and safety standards found "
             f"partial overlap with ISO 9001 documentation requirements but no coverage of model "
             f"versioning. The authors propose a minimum evidence record: source, retrieval date, "
             f"extraction method, reviewer identity, and the decision the evidence informed."),
        ]

        count = max(4, min(len(corpus_templates), profile.sources))
        documents: list[DemoDocument] = []
        for index, (kind, tier, url_template, body) in enumerate(corpus_templates[:count]):
            documents.append(DemoDocument(
                title=f"{kind}: {label}",
                url=url_template.format(slug=_slug(question)),
                tier=tier,
                body=body,
                published=f"202{5 - (index % 3)}-0{(index % 9) + 1}-1{index % 9}",
            ))
        return documents

    def hits(self, documents: list[DemoDocument]) -> list[SearchHit]:
        hits = []
        for index, doc in enumerate(documents):
            hits.append(SearchHit(
                title=doc.title, url=canonicalize_url(doc.url), snippet=doc.body[:220],
                engine="demo", tier=doc.tier, rank=index,
                published_at=doc.published, score=1.0 - index * 0.02,
            ))
        return hits

    def sources(self, documents: list[DemoDocument]) -> tuple[list[Source], dict[str, str]]:
        sources: list[Source] = []
        texts: dict[str, str] = {}
        for index, doc in enumerate(documents, start=1):
            source_id = f"S{index}"
            sources.append(Source(
                id=source_id, url=doc.url, title=doc.title,
                domain=(re.sub(r"^www\.", "", doc.url.split("/")[2])),
                snippet=doc.body[:240], tier=doc.tier, engine="demo",
                published_at=doc.published, fetched=True, status_code=200,
                word_count=len(doc.body.split()), score=1.0 - index * 0.02,
                excerpt=doc.body[:320], content_hash=content_hash(doc.body),
                accessed_at=iso_now(),
                snapshot_url=archive_snapshot_url(doc.url, iso_now()),
            ))
            texts[source_id] = doc.body
        return sources, texts

    # -- synthesis --------------------------------------------------------- #
    def findings(self, question: str, sources: list[Source],
                 texts: dict[str, str]) -> list[Finding]:
        rows = [
            ("Organisations that assign a named evidence owner see materially less rework.",
             "S1", 0, ("S6",)),
            ("Source traceability is the dominant adoption blocker, cited by 41% of practitioners.",
             "S2", 1, ("S1",)),
            ("Most published benchmarks use evaluation data drawn from the training distribution.",
             "S3", 2, ("S4",)),
            ("Independent replication reproduces direction but only about half the reported effect size.",
             "S4", 0, ("S3",)),
            ("Liability rules for generated research outputs diverge across jurisdictions.",
             "S5", 2, ("S8",)),
            ("Failures are usually visible in operational data weeks before escalation.",
             "S6", 1, ("S2",)),
            ("Median payback is 14 months, but the bottom quartile never recovers cost.",
             "S7", 0, ("S1",)),
            ("No current standard covers model versioning in the evidence record.",
             "S8", 3, ("S5",)),
        ]
        findings: list[Finding] = []
        for index, (statement, source_id, sentence_index, corroborating) in enumerate(rows, start=1):
            if source_id not in texts:
                continue
            sentences = re.split(r"(?<=[.!?])\s+", texts[source_id])
            quote = sentences[sentence_index] if sentence_index < len(sentences) else sentences[0]
            source_ids = [source_id, *[sid for sid in corroborating if sid in texts]]
            findings.append(Finding(
                id=f"F{index}", statement=statement,
                detail="Deterministic demo evidence. Demo mode does not touch the live web.",
                quote=quote, source_ids=source_ids,
                confidence="medium", tags=["demo"],
            ))
        return findings[:8]

    def synthesis(self, question: str) -> Synthesis:
        return Synthesis(
            key_themes=[
                "Practice is consolidating from ad-hoc experiments into governed, auditable workflows.",
                "Evidence quality, not raw capability, is the binding constraint on adoption.",
                "Review overhead is systematically undercounted in ROI claims.",
                "Independent replication consistently shrinks reported effect sizes.",
            ],
            consensus=[
                "Traceability and ownership improve outcomes across sectors.",
                "Published benchmarks are weaker than they appear.",
                "Governance cost is real and should be modelled explicitly.",
            ],
            conflicts=[
                "Vendor analyses report larger gains than independent replications.",
                "Jurisdictions disagree on where liability should sit.",
            ],
            gaps=[
                "No long-run controlled study covers small organisations.",
                "Failure reporting is sparse and survivorship-biased.",
            ],
            sub_questions=["What does the current evidence base establish, and how strong is it?"],
        )

    def critique(self, question: str) -> Critique:
        return Critique(
            logical_flaws=[
                "Several claims treat correlation between governance maturity and outcomes as causal.",
                "The 14-month payback figure is a median and hides a long, costly tail.",
            ],
            missing_perspectives=[
                "Small organisations and low-resource teams are under-sampled.",
                "Worker-level effects and deskilling risk are not addressed.",
            ],
            bias_risks=[
                "Vendor benchmarks and practitioner surveys have different incentive structures.",
                "Failure postmortems are self-selected and likely undercount silent failures.",
            ],
            overstatements=[
                "Headline accuracy claims are not comparable across evaluation sets.",
                "Confidence intervals are absent from most reported outcome figures.",
            ],
            reliability_concerns=[
                "Several sources are secondary analyses of the same underlying datasets.",
                "Publication dates cluster in a narrow window.",
            ],
            confidence="MEDIUM",
            justification=(
                "Directionally consistent across independent sources, but effect sizes vary widely "
                "and the evidence base under-represents small organisations."
            ),
            verdict="Proceed with a bounded pilot and instrumented review costs.",
        )

    def report(self, question: str, sources: list[Source]) -> Report:
        return Report(
            title=self.short_question(question),
            executive_summary=(
                "The retrieved evidence supports a cautious, instrumented adoption path rather "
                "than a wholesale shift. The strongest signal across sources is that ownership "
                "and traceability improve outcomes more reliably than tool choice [S1][S2]. "
                "Reported gains are real but smaller under independent replication [S4], and "
                "payback is uneven [S7]. The practical constraint is review capacity, not "
                "capability."
            ),
            background=(
                "Organisations evaluating this question face a fragmented evidence base: vendor "
                "benchmarks, practitioner surveys and a small number of independent studies. "
                "Each has different incentives and different failure modes, which makes naive "
                "comparison hazardous."
            ),
            analysis=(
                "Three mechanisms recur. First, named ownership creates accountability for "
                "evidence quality, which shows up as reduced rework [S1]. Second, traceability "
                "requirements slow review but catch errors earlier [S2][S6]. Third, benchmark "
                "selection effects inflate reported capability, so procurement should demand "
                "held-out evaluation [S3].\n\n"
                "Cost evidence is bimodal: median payback is attractive, but a substantial "
                "minority never recovers implementation cost once review overhead is included "
                "[S7]. Governance frameworks have not converged, and none define acceptable "
                "evidence quality [S5][S8]."
            ),
            key_findings=[
                "Named evidence ownership reduces rework in longitudinal field data [S1].",
                "Traceability is the top adoption blocker for practitioners [S2].",
                "Most vendor benchmarks use in-distribution evaluation sets [S3].",
                "Independent replication reproduces direction but not magnitude [S4].",
                "Median payback masks a costly bottom quartile [S7].",
                "Failures surface in operational data before they are escalated [S6].",
                "No current standard covers model versioning in the evidence record [S8].",
            ],
            critical_perspectives=(
                "The evidence base over-represents organisations with mature governance and "
                "under-reports silent failures. Treat effect sizes as upper bounds."
            ),
            conclusion=(
                "This direction is worth pursuing where review capacity exists and success can "
                "be measured at the level of verified decisions rather than volume of output."
            ),
            recommendations=[
                "Assign a named evidence owner for every workflow that informs a decision.",
                "Require line-level citations and record retrieval dates in the evidence log.",
                "Instrument review cost and rework volume before scaling.",
                "Demand held-out evaluation sets from vendors.",
                "Run a bounded pilot in one jurisdiction before multi-region rollout.",
            ],
            limitations=[
                "Demo mode uses synthetic evidence for product validation.",
                "Small organisations are under-represented in the source base.",
            ],
            citations=[
                {"id": s.id, "title": s.title, "url": s.url, "domain": s.domain} for s in sources
            ],
            citation_coverage=1.0,
        )

    # -- helpers ------------------------------------------------------------ #
    def short_question(self, question: str, limit: int = 88) -> str:
        text = " ".join((question or "").split()).strip()
        if not text:
            return "Research brief"
        if len(text) > limit:
            text = text[: limit - 1].rsplit(" ", 1)[0] + "…"
        return text[:1].upper() + text[1:]

    @staticmethod
    def topic(question: str) -> str:
        stop = {"what", "how", "why", "when", "which", "who", "is", "are", "the",
                "a", "an", "of", "for", "in", "on", "to", "and", "does", "do",
                "will", "can", "should", "latest", "current", "research", "evidence"}
        words = [w for w in re.findall(r"[a-zA-Z0-9\-]+", question.lower()) if w not in stop]
        return " ".join(words[:7]) or "the topic"
