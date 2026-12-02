"""OnexusAgentsClient works offline against a small local catalog (from_local)."""

import json
from datetime import UTC, datetime

import pytest

from pipeline.client import OnexusAgentsClient


def _agent(slug, category, score, *, name=None, tagline="A helpful tool.", tags=(),
           runnable=False, frameworks=(), benchmarked=False):
    now = datetime.now(UTC).isoformat()
    return {
        "slug": slug,
        "name": name or slug,
        "tagline": tagline,
        "category": category,
        "tags": list(tags),
        "author": {"type": "user", "handle": "someone", "url": "https://github.com/someone"},
        "source": {"primary": "github", "github": f"someone/{slug}"},
        "license": "MIT",
        "metrics": {"stars": 10, "frameworks": list(frameworks)},
        "benchmarks": (
            [{"name": "bench", "score": 1.0, "as_of": "2026-01-01",
              "source_url": "https://example.com/b"}]
            if benchmarked else []
        ),
        "runnable": runnable,
        "composite_score": score,
        "discovered_via": "seed",
        "first_seen_at": now,
        "last_refreshed_at": now,
    }


AGENTS = [
    _agent("alpha", "coding", 0.5, runnable=True, frameworks=["langchain"], benchmarked=True),
    _agent("bravo", "coding", 0.9, runnable=True, frameworks=["crewai"]),
    _agent("charlie", "coding", 0.7, runnable=False, frameworks=["langchain"]),
    _agent("delta", "research", 0.8, runnable=True, frameworks=["langchain"]),
    # name match (low score) vs tagline-only match (high score) for query "rag"
    _agent("rag-tool", "research", 0.1, name="rag-tool"),
    _agent("echo", "writing", 0.95, tagline="Helps with a rag pipeline."),
]


@pytest.fixture
def client(tmp_path):
    for a in AGENTS:
        d = tmp_path / "catalog" / a["category"]
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{a['slug']}.json").write_text(json.dumps(a))
    # ignored: underscore dir, and a malformed file
    (tmp_path / "catalog" / "_meta").mkdir()
    (tmp_path / "catalog" / "_meta" / "x.json").write_text("{}")
    (tmp_path / "catalog" / "coding" / "broken.json").write_text("not json")
    return OnexusAgentsClient.from_local(tmp_path)


def slugs(agents):
    return [a.slug for a in agents]


def test_from_local_requires_catalog_dir(tmp_path):
    with pytest.raises(ValueError):
        OnexusAgentsClient.from_local(tmp_path)


def test_init_requires_exactly_one_backend(tmp_path):
    with pytest.raises(ValueError):
        OnexusAgentsClient()
    with pytest.raises(ValueError):
        OnexusAgentsClient(base_url="http://x", local_path=tmp_path)


def test_from_url_builds_client_without_network():
    c = OnexusAgentsClient.from_url("http://example.invalid/")
    assert c.base_url == "http://example.invalid"


def test_list_agents_sorted_by_score_and_skips_bad_files(client):
    assert slugs(client.list_agents()) == [
        "echo", "bravo", "delta", "charlie", "alpha", "rag-tool",
    ]


def test_list_agents_filters_and_together(client):
    assert slugs(client.list_agents(category="coding")) == ["bravo", "charlie", "alpha"]
    assert slugs(client.list_agents(category="coding", runnable=True)) == ["bravo", "alpha"]
    assert slugs(client.list_agents(category="coding", runnable=True, framework="langchain")) == [
        "alpha"
    ]
    assert slugs(client.list_agents(framework="langchain", runnable=False)) == ["charlie"]
    assert slugs(client.list_agents(benchmarked=True)) == ["alpha"]
    assert client.list_agents(category="writing", runnable=True) == []


def test_get_agent(client):
    a = client.get_agent("coding", "alpha")
    assert a is not None and a.slug == "alpha"
    assert client.get_agent("coding", "alpha") is a  # cached
    assert client.get_agent("coding", "nope") is None
    assert client.get_agent("nope", "alpha") is None


def test_runnable_only_sorted_by_composite_score(client):
    result = client.runnable_only()
    assert slugs(result) == ["bravo", "delta", "alpha"]
    assert all(a.runnable for a in result)


def test_by_framework(client):
    assert slugs(client.by_framework("langchain")) == ["delta", "charlie", "alpha"]
    assert slugs(client.by_framework("crewai")) == ["bravo"]
    assert client.by_framework("dspy") == []


def test_search_ranks_name_matches_first(client):
    assert slugs(client.search("rag")) == ["rag-tool", "echo"]


def test_search_requires_all_tokens_and_handles_empty(client):
    assert slugs(client.search("alpha coding")) == ["alpha"]
    assert client.search("alpha writing") == []
    assert client.search("   ") == []
    assert client.search("zzzz") == []


def test_search_limit(client):
    assert len(client.search("a", limit=2)) == 2


def test_categories_lists_sorted_slugs_excluding_underscore(client):
    assert client.categories() == ["coding", "research", "writing"]
