from __future__ import annotations

import json

from nexus.crawl import BM25, chunk_text, extract_page, hamming, simhash
from nexus.demo import DemoEngine
from nexus.llm import extract_json, schema_example
from nexus.net import parse_robots
from nexus.models import Finding, QueryPlan, Source
from nexus.rag import cosine, embed, quote_support, sanitize_citations, verify_findings
from nexus.search import canonicalize_url


def test_canonicalize_url_normalizes_tracking_and_host():
    url = "https://WWW.Example.com:443/a/b/?utm_source=x&b=2&a=1#frag"
    assert canonicalize_url(url) == "https://example.com/a/b?a=1&b=2"
    assert canonicalize_url("//example.com/x") == "https://example.com/x"
    assert canonicalize_url("ftp://example.com/x") == ""


def test_extract_page_pulls_article_text():
    html = """
    <html><head><title>Test Doc</title>
    <meta property="og:title" content="A Real Title">
    <meta property="article:published_time" content="2025-03-04T10:00:00Z">
    <script>var junk = 1;</script></head>
    <body>
      <nav><a href="/">Home</a><a href="/about">About</a></nav>
      <article>
        <h1>Heading</h1>
        <p>""" + "This is a substantive paragraph about evidence and methods. " * 6 + """</p>
        <p>""" + "A second paragraph adds detail, numbers, and a conclusion. " * 6 + """</p>
      </article>
      <footer>All rights reserved</footer>
    </body></html>
    """
    page = extract_page(html, "https://example.com/doc")
    assert page.title == "A Real Title"
    assert page.published_at == "2025-03-04T10:00:00Z"
    assert page.word_count > 40
    assert page.ok is True
    assert "substantive paragraph" in page.text
    assert "All rights reserved" not in page.text


def test_chunking_produces_bounded_passages():
    text = " ".join(f"Sentence number {i} explains a distinct idea clearly." for i in range(80))
    passages = chunk_text(text, source_id="S1", max_chars=400, overlap=60, max_chunks=20)
    assert passages
    assert all(passage.source_id == "S1" for passage in passages)
    assert passages[0].id == "S1-p1"
    assert len(passages) <= 20
    assert len(passages[0].text) <= 520


def test_simhash_detects_near_duplicates():
    a = "Artificial intelligence is transforming research workflows across many industries."
    b = "Artificial intelligence is transforming research workflows across many industries today."
    c = "Marine biology studies the behaviour of octopuses in tidal ecosystems."
    assert hamming(simhash(a), simhash(b)) < 12
    assert hamming(simhash(a), simhash(c)) > 12


def test_bm25_ranks_relevant_document_first():
    documents = [
        "Quantum computers use qubits and error correction to factor integers.",
        "Gardening guides explain soil pH, compost and tomato pruning.",
        "Clinical trials test drug efficacy against placebo in randomised cohorts.",
    ]
    index = BM25(documents)
    scores = index.scores("qubit error correction")
    assert scores.index(max(scores)) == 0


def test_embeddings_rank_semantically_similar_text():
    query = embed("citation verification for research claims")
    near = embed("verifying quotes and citations in research evidence")
    far = embed("tomato plants need sunlight and water")
    assert cosine(query, near) > cosine(query, far)


def test_quote_support_levels():
    source = "Teams that assigned a named evidence owner reported a 24% reduction in rework."
    assert quote_support("reported a 24% reduction in rework", source)[1] == "supported"
    assert quote_support("reported a reduction in rework", source)[1] in {"supported", "partial"}
    assert quote_support("completely unrelated claim about weather", source)[1] == "unsupported"


def test_verify_findings_marks_supported_and_unsupported():
    sources = {"S1": Source(id="S1", url="https://example.com/a", title="A", domain="example.com")}
    texts = {"S1": "The study found a 31% reduction in review time after automation."}
    findings = [
        Finding(id="F1", statement="Review time fell 31%.", quote="31% reduction in review time",
                source_ids=["S1"]),
        Finding(id="F2", statement="Costs doubled.", quote="costs doubled overnight",
                source_ids=["S1"]),
    ]
    verified, stats = verify_findings(findings, sources, {}, texts)
    assert verified[0].confidence == "high"
    assert verified[1].confidence == "low"
    assert stats.supported == 1
    assert stats.unsupported == 1
    assert stats.coverage < 1.0


def test_agreement_counts_only_multi_domain_findings():
    sources = {
        "S1": Source(id="S1", url="https://a.example/1", title="A", domain="a.example"),
        "S2": Source(id="S2", url="https://b.example/2", title="B", domain="b.example"),
    }
    texts = {
        "S1": "Ownership reduced rework by a meaningful margin across teams.",
        "S2": "Traceability requirements caught errors earlier in review.",
    }
    findings = [
        Finding(id="F1", statement="Ownership reduced rework.",
                quote="Ownership reduced rework", source_ids=["S1", "S2"]),
        Finding(id="F2", statement="Traceability caught errors.",
                quote="Traceability requirements caught errors", source_ids=["S2"]),
    ]
    _, stats = verify_findings(findings, sources, {}, texts)
    assert stats.agreement == 0.5  # one of two findings spans two domains
    assert stats.distinct_domains == 2


def test_extract_json_handles_fences_prose_and_trailing_commas():
    fenced = '```json\n{"a": 1}\n```'
    assert extract_json(fenced) == {"a": 1}
    prose = 'Sure! Here is the result: {"a": {"b": 2}} Hope that helps.'
    assert extract_json(prose)["a"]["b"] == 2
    trailing = '{"items": [1, 2,],}'
    assert extract_json(trailing)["items"] == [1, 2]


def test_schema_example_is_valid_json_with_expected_keys():
    example = json.loads(schema_example(QueryPlan))
    assert set(example) == {"sub_questions", "queries"}
    assert isinstance(example["queries"], list)


def test_robots_longest_match_wins():
    rules = parse_robots(
        "User-agent: *\nDisallow: /private\nAllow: /private/public\nCrawl-delay: 2\n"
    )
    assert rules.permitted("/private/public/report") is True
    assert rules.permitted("/private/secret") is False
    assert rules.permitted("/blog") is True
    assert rules.crawl_delay == 2.0


def test_sanitize_citations_drops_unknown_ids():
    text = "Claim one [S1], claim two [S9], claim three [2]."
    assert sanitize_citations(text, {"S1", "S2"}) == "Claim one [S1], claim two , claim three [S2]."


def test_demo_engine_is_deterministic():
    engine = DemoEngine(0)
    profile = engine_profile()
    first = engine.documents("How does AI affect due diligence?", profile)
    second = engine.documents("How does AI affect due diligence?", profile)
    assert [doc.title for doc in first] == [doc.title for doc in second]
    assert len(first) >= 4


def engine_profile():
    from nexus.config import DEPTH_PROFILES
    return DEPTH_PROFILES["standard"]
