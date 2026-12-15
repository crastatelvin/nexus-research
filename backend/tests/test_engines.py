"""Phase 4: new engine parsers, Tor status, citation provenance."""
from __future__ import annotations

from nexus.config import Settings
from nexus.search import (
    Bing,
    Crossref,
    EuropePMC,
    GitLab,
    OpenAlex,
    SemanticScholar,
    StackExchange,
)


def _engine(cls):
    return cls(Settings(providers=[]), http=None, store=None)


def test_openalex_parser():
    hits = _engine(OpenAlex)._parse({"results": [
        {"id": "https://openalex.org/W1", "title": "Deep Results", "publication_year": 2024,
         "doi": "https://doi.org/10.1000/xyz",
         "primary_location": {"landing_page_url": "https://doi.org/10.1000/xyz"}},
    ]}, 5)
    assert hits[0].title == "Deep Results"
    assert hits[0].published_at == "2024-01-01"
    assert hits[0].extra["doi"] == "10.1000/xyz"
    assert hits[0].tier == "academic"


def test_crossref_parser():
    hits = _engine(Crossref)._parse({"message": {"items": [
        {"DOI": "10.1/abc", "title": ["Crossref Title"],
         "published-online": {"date-parts": [[2023]]}},
    ]}}, 5)
    assert hits[0].url == "https://doi.org/10.1/abc"
    assert hits[0].published_at == "2023-01-01"


def test_semantic_scholar_and_europepmc_parsers():
    hits = _engine(SemanticScholar)._parse({"data": [
        {"title": "S2 Paper", "url": "https://semanticscholar.org/paper/x",
         "publicationDate": "2024-05-01", "abstract": "We show results."},
    ]}, 5)
    assert hits[0].snippet.startswith("We show")
    assert hits[0].published_at == "2024-05-01"

    hits = _engine(EuropePMC)._parse({"resultList": {"result": [
        {"title": "PMC Study", "pmid": "12345", "pubYear": "2022", "abstractText": "Findings."},
    ]}}, 5)
    assert hits[0].url == "https://europepmc.org/article/MED/12345"


def test_gitlab_stackexchange_bing_parsers():
    hits = _engine(GitLab)._parse([{"name_with_namespace": "grp/proj",
                                    "web_url": "https://gitlab.com/grp/proj",
                                    "description": "A tool"}], 5)
    assert hits[0].tier == "code" and hits[0].url.endswith("grp/proj")

    hits = _engine(StackExchange)._parse({"items": [
        {"title": "How to &quot;x&quot;?", "link": "https://stackoverflow.com/q/1", "score": 9},
    ]}, 5)
    assert hits[0].title == 'How to "x"?'

    bing = _engine(Bing)
    assert not bing.available()  # no key in test settings
    hits = bing._parse({"webPages": {"value": [
        {"name": "Result", "url": "https://example.com", "snippet": "snip"}]}}, 5)
    assert hits[0].engine == "bing"


def test_tor_status_endpoint(client):
    resp = client.get("/api/network/tor-status")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["onion_ready"] is False  # nothing listening in the test env
    assert body["configured"] is False
    assert {c["port"] for c in body["checked"]} == {9050, 9150}


def test_demo_sources_carry_provenance(client):
    from tests.conftest import wait_for_run

    created = client.post("/api/runs", json={
        "question": "Provenance probe?", "depth": "quick", "mode": "demo"})
    payload = wait_for_run(client, created.json()["run_id"])
    source = payload["result"]["sources"][0]
    assert source["accessed_at"]
    assert source["snapshot_url"].startswith("https://web.archive.org/web/")
    assert source["content_hash"]
    claim = payload["result"]["findings"][0]["claims"][0]
    assert claim["char_start"] is not None and claim["char_end"] > claim["char_start"]
