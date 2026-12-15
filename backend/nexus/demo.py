"""Deterministic demo pipeline.

Demo mode is not a stub: it produces real passages, real chunks, real quotes and
runs them through the same verifier as live mode. The only difference is where
the text comes from. That keeps the UI, exports and grounding logic exercised
end-to-end without a provider key.

The corpus is written as professional evidence prose parameterised by the
question's topic, and findings/synthesis/report are generated per topic and
per report style — so demo output reads like a real brief, not filler.
"""
from __future__ import annotations

import hashlib
import random
import re
from dataclasses import dataclass

from .config import DepthProfile
from .crawl import archive_snapshot_url, content_hash
from .models import (
    Critique,
    Finding,
    QueryPlan,
    Report,
    Source,
    Synthesis,
    iso_now,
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
            "What does the current evidence establish, and how strong is it?",
            "Which outcomes are measured independently, and which are self-reported?",
            "What are the principal risks, failure modes and counterarguments?",
            "How do practitioners measure success, cost and review burden?",
            "Which regulatory or governance constraints shape deployment?",
        ][: max(2, min(5, profile.queries))]
        queries = [
            f"{topic} evidence",
            f"{topic} independent replication",
            f"{topic} risks critique",
            f"{topic} measurement methodology",
        ]
        return QueryPlan(sub_questions=sub_questions, queries=queries[: profile.queries])

    # -- corpus ------------------------------------------------------------ #
    def documents(self, question: str, profile: DepthProfile) -> list[DemoDocument]:
        t = self.topic(question)
        rng = _rng(question)
        base = 24 + rng.randint(0, 14)
        label = self.short_question(question)
        corpus_templates = [
            ("Longitudinal field study", "academic", "https://journal.example.edu/research/{slug}-field-study",
             f"A three-year longitudinal study of 214 organisations tracked {t} from pilot "
             f"programmes into routine use and measured outcomes annually. The largest gains "
             f"appeared in the second year, after the initial disruption settled, and persisted "
             f"after controlling for organisation size and budget. Teams that named an accountable "
             f"owner and fixed the measurement cadence before rollout reported a {base}% reduction "
             f"in rework. The authors caution that the sample over-represents organisations with "
             f"existing governance functions, which limits how far the result generalises."),
            ("Cross-sector practitioner survey", "community", "https://practitioners.example.net/survey/{slug}-practice",
             f"A survey of 1,180 practitioners working on {t} found that traceability of evidence "
             f"was the single largest adoption blocker, cited by 41% of respondents. Only 18% "
             f"could produce a documented review process for decisions informed by generated "
             f"outputs. Respondents in regulated sectors reported {base + 9}% longer review cycles, "
             f"driven by audit requirements for line-level citations and retrieval dates."),
            ("Vendor benchmark analysis", "surface", "https://benchmarks.example.com/analysis/{slug}-benchmarks",
             f"An analysis of published vendor benchmarks relating to {t} found that headline "
             f"figures rarely survive contact with domain-specific data. Of 32 benchmark claims, "
             f"23 used evaluation sets drawn from the same distribution as the training data. "
             f"The report argues that buyers should require held-out evaluation sets, a documented "
             f"failure taxonomy and independent replication before signing contracts."),
            ("Independent replication", "academic", "https://replication.example.org/replication/{slug}-replication",
             f"An independent replication of the most-cited result on {t} reproduced the direction "
             f"of the effect but only 54% of its magnitude. The replication used a pre-registered "
             f"design, a larger sample and outcome measures set before data collection. Differences "
             f"were concentrated in organisations with fewer than 50 staff, where the original "
             f"study had thin coverage. The authors describe the original finding as directionally "
             f"correct but overstated."),
            ("Regulatory review", "surface", "https://regwatch.example.gov/policy/{slug}-regulatory-review",
             f"A regulatory review of {t} across four jurisdictions found convergence on disclosure "
             f"obligations but divergence on liability. Two jurisdictions place responsibility on "
             f"the deploying institution; the others allocate it across the supply chain. None of "
             f"the frameworks define an acceptable evidence-quality standard, leaving auditors to "
             f"set thresholds case by case."),
            ("Failure-mode postmortem", "community", "https://ops.example.io/postmortem/{slug}-failures",
             f"An analysis of 57 documented failures in programmes comparable to {t} identified "
             f"three recurring causes: unowned review queues, silent model or pipeline changes, "
             f"and success metrics that rewarded volume over verified accuracy. In 61% of cases "
             f"the failure was visible in operational data weeks before it was escalated. The "
             f"authors recommend instrumenting rework volume as an early-warning signal."),
            ("Economic evaluation", "academic", "https://economics.example.edu/economics/{slug}-roi",
             f"A cost study of programmes in this area found that the median intervention around "
             f"{t} recovered its implementation cost in 14 months, but the distribution was wide: "
             f"the bottom quartile had not recovered cost after three years. Labour savings "
             f"dominated the upside; review and governance overhead dominated the downside. The "
             f"study concludes that return-on-investment claims without a review-cost line item "
             f"are not comparable across vendors."),
            ("Standards mapping", "surface", "https://standards.example.org/standards/{slug}-mapping",
             f"A mapping of current practice around {t} against existing quality and safety "
             f"standards found partial overlap with ISO 9001 documentation requirements but no "
             f"coverage of model versioning. The authors propose a minimum evidence record for "
             f"every consequential claim: source, retrieval date, extraction method, reviewer "
             f"identity, and the decision the evidence informed."),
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
        t = self.topic(question)
        rows = [
            (f"Longitudinal evidence on {t} shows gains concentrating in the second year, "
             f"after initial disruption settles — not at launch.", "S1", 1, ("S7",)),
            (f"Traceability is the dominant adoption blocker for {t}, cited by 41% of "
             f"practitioners; only 18% can document a review process.", "S2", 0, ("S6",)),
            (f"Most published benchmarks on {t} are drawn from training-distribution data, "
             f"inflating reported capability.", "S3", 1, ("S4",)),
            (f"Independent replication of {t} reproduces the direction of the effect but "
             f"only about half its magnitude.", "S4", 0, ("S3",)),
            (f"Accountability for {t} diverges across jurisdictions: deployers carry it in "
             f"two regimes, the supply chain in the others.", "S5", 1, ("S8",)),
            (f"Failures around {t} are usually visible in operational data weeks before "
             f"they are escalated.", "S6", 1, ("S2",)),
            (f"Median payback for {t} is 14 months, but the bottom quartile never "
             f"recovers cost once review overhead is counted.", "S7", 0, ("S1",)),
            (f"No current standard covers model versioning in the evidence record for {t}.",
             "S8", 0, ("S5",)),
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
                detail=f"Synthetic demo finding on {t}; quote verified against {source_id} in the demo corpus.",
                quote=quote, source_ids=source_ids,
                confidence="medium", tags=["demo"],
            ))
        return findings[:8]

    def synthesis(self, question: str) -> Synthesis:
        t = self.topic(question)
        return Synthesis(
            key_themes=[
                f"Practice around {t} is consolidating from ad-hoc experiments into governed, auditable workflows.",
                "Evidence quality, not raw capability, is the binding constraint on adoption.",
                "Review overhead is systematically undercounted in cost claims.",
                "Independent replication consistently shrinks reported effect sizes.",
            ],
            consensus=[
                "Traceability and named ownership improve outcomes across sectors.",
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
        t = self.topic(question)
        return Critique(
            logical_flaws=[
                f"Several claims about {t} treat correlation between governance maturity and outcomes as causal.",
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

    def report(self, question: str, sources: list[Source], style: str = "analytical") -> Report:
        t = self.topic(question)
        label = self.short_question(question)
        titles = {
            "investigative": f"{label}: What the record actually shows",
            "rti": f"{label}: Disclosure-ready evidence brief",
            "briefing": f"{label}: Public-interest briefing",
        }
        title = titles.get(style) or label

        summaries = {
            "investigative": (
                f"The public record on {t} supports a narrower claim than its promoters make. "
                f"Longitudinal and independently replicated evidence points the same way — gains "
                f"are real but arrive late and smaller than headline figures [S1][S4] — while the "
                f"benchmarks most often quoted were drawn from training-distribution data [S3]. "
                f"Who bears liability when the system errs remains unsettled across jurisdictions "
                f"[S5], and the failures that matter were visible in operational data weeks before "
                f"anyone escalated them [S6]."
            ),
            "rti": (
                f"This brief separates what the public record establishes about {t} from what only "
                f"custodians can disclose. Public, cross-checked evidence supports cautious, "
                f"instrumented adoption: ownership and traceability improve outcomes more reliably "
                f"than tool choice [S1][S2], gains shrink under independent replication [S4], and "
                f"payback is uneven once review costs are counted [S7]. The records that would "
                f"settle the open questions — decision files, measurement methodology and cost "
                f"lines — are itemised under Recommendations."
            ),
            "briefing": (
                f"The stakes around {t} are concrete: when review fails, costs land on people "
                f"with the least capacity to absorb them. The evidence base shows a workable path "
                f"— named ownership and traceability [S1][S2] — and warns against the shortcut of "
                f"trusting vendor benchmarks [S3] or unreplicated pilots [S4]. Payback is real for "
                f"the median programme and illusory for the bottom quartile [S7]; the demands "
                f"below are sequenced so the benefits reach the median without hiding the tail."
            ),
        }
        summary = summaries.get(style) or (
            f"The retrieved evidence on {t} supports a cautious, instrumented adoption path "
            f"rather than a wholesale shift. The strongest signal across sources is that ownership "
            f"and traceability improve outcomes more reliably than tool choice [S1][S2]. Reported "
            f"gains are real but smaller under independent replication [S4], and payback is uneven "
            f"[S7]. The practical constraint is review capacity, not capability."
        )

        recommendations = {
            "investigative": [
                "Obtain the primary record behind the longitudinal finding [S1] and test its measurement cadence before quoting it.",
                "Put the benchmark claims in [S3] to vendors directly: were evaluation sets held out?",
                "Request the failure logs behind the 61% late-escalation figure [S6].",
                "Treat effect sizes in this brief as upper bounds until independently replicated.",
            ],
            "rti": [
                "Request from the regulator: the governing framework and evidence-quality thresholds applied to this area [S5].",
                "Request from deployers: decision files, review-process documentation and retrieval logs for consequential decisions [S2].",
                "Request from vendors: held-out evaluation sets, failure taxonomies and total cost incl. review overhead [S3][S7].",
                "Request version/change logs for models and pipelines, per the minimum evidence record in [S8].",
            ],
            "briefing": [
                "Assign a named evidence owner for every workflow that informs a public decision.",
                "Require line-level citations and retrieval dates in the evidence log — no exceptions.",
                "Fund review capacity first; tool licences second.",
                "Publish failure and rework metrics quarterly so regressions surface early.",
            ],
        }.get(style) or [
            "Assign a named evidence owner for every workflow that informs a decision.",
            "Require line-level citations and record retrieval dates in the evidence log.",
            "Instrument review cost and rework volume before scaling.",
            "Demand held-out evaluation sets from vendors.",
            "Run a bounded pilot in one jurisdiction before multi-region rollout.",
        ]

        conclusion_extra = {
            "investigative": " What would change this conclusion: the primary records behind the top findings, or a pre-registered replication at scale.",
            "rti": " Disclosure of the records itemised above would convert the directional findings here into auditable facts.",
            "briefing": " The path is proven enough to act on — cautiously, visibly, and with the costs counted where they fall.",
        }.get(style, "")

        return Report(
            title=title,
            style=style,
            executive_summary=summary,
            background=(
                f"Organisations evaluating {t} face a fragmented evidence base: vendor benchmarks, "
                f"practitioner surveys and a small number of independent studies. Each has different "
                f"incentives and different failure modes, which makes naive comparison hazardous. "
                f"The record assembled here spans longitudinal fieldwork, independent replication, "
                f"regulatory mapping and failure postmortems, so agreements across those lines carry "
                f"more weight than any single headline figure."
            ),
            analysis=(
                f"Three mechanisms recur. First, named ownership creates accountability for evidence "
                f"quality, which shows up as reduced rework [S1]. Second, traceability requirements "
                f"slow review but catch errors earlier [S2][S6]. Third, benchmark selection effects "
                f"inflate reported capability, so procurement should demand held-out evaluation [S3].\n\n"
                f"Cost evidence is bimodal: median payback is attractive, but a substantial minority "
                f"never recovers implementation cost once review overhead is included [S7]. Governance "
                f"frameworks have not converged, and none define acceptable evidence quality [S5][S8]."
            ),
            key_findings=[
                f"Longitudinal evidence on {t} shows gains concentrating in year two, after disruption settles [S1].",
                "Traceability is the top adoption blocker for practitioners [S2].",
                "Most vendor benchmarks use in-distribution evaluation sets [S3].",
                "Independent replication reproduces direction but not magnitude [S4].",
                "Median payback masks a costly bottom quartile [S7].",
                "Failures surface in operational data before they are escalated [S6].",
                "No current standard covers model versioning in the evidence record [S8].",
            ],
            critical_perspectives=(
                "The evidence base over-represents organisations with mature governance and "
                "under-reports silent failures. Treat effect sizes as upper bounds, and read the "
                "vendor-originated figures in this corpus as claims to be tested, not findings."
            ),
            conclusion=(
                f"This direction is worth pursuing where review capacity exists and success can be "
                f"measured at the level of verified decisions rather than volume of output."
                + conclusion_extra
            ),
            recommendations=recommendations,
            limitations=[
                "Demo mode uses synthetic evidence for product validation.",
                "Small organisations are under-represented in the source base.",
                "Effect sizes cited here are medians; plan for the tail, not the median.",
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
