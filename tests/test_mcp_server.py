"""MCP tool handlers, exercised offline against a tiny local catalog."""
from __future__ import annotations

import json

import pytest

from pipeline.client import OnexusAgentsClient
from pipeline.mcp_server import handle_tool


def _agent(slug, category, *, runnable, adapter_ref, score, tags, frameworks):
    return {
        "slug": slug,
        "name": slug.title(),
        "tagline": f"{slug} test agent",
        "category": category,
        "tags": tags,
        "author": {"type": "user", "handle": "t", "url": "https://example.com/t"},
        "source": {"primary": "github", "github": f"t/{slug}"},
        "license": "MIT",
        "metrics": {"stars": 10, "frameworks": frameworks},
        "runnable": runnable,
        "adapter_ref": adapter_ref,
        "composite_score": score,
        "rank_in_category": 1,
        "discovered_via": "seed",
        "first_seen_at": "2025-01-01T00:00:00Z",
        "last_refreshed_at": "2025-01-02T00:00:00Z",
    }


@pytest.fixture
def client(tmp_path):
    agents = [
        _agent("alpha", "coding", runnable=True, adapter_ref="adapters/alpha/mcp.json",
               score=0.9, tags=["rag"], frameworks=["mcp"]),
        _agent("beta", "coding", runnable=False, adapter_ref=None,
               score=0.5, tags=["lint"], frameworks=[]),
        _agent("gamma", "web-dev", runnable=False, adapter_ref=None,
               score=0.7, tags=["scraper"], frameworks=["langchain"]),
    ]
    for a in agents:
        d = tmp_path / "catalog" / a["category"]
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{a['slug']}.json").write_text(json.dumps(a))
    return OnexusAgentsClient.from_local(tmp_path)


def _call(client, name, args):
    return json.loads(handle_tool(client, name, args))


def test_browse_lists_all_sorted_by_score(client):
    out = _call(client, "nexus_agents_browse", {})
    assert [a["slug"] for a in out] == ["alpha", "gamma", "beta"]


def test_browse_filters_and_limit(client):
    assert [a["slug"] for a in _call(client, "nexus_agents_browse", {"category": "coding"})] == ["alpha", "beta"]
    assert [a["slug"] for a in _call(client, "nexus_agents_browse", {"runnable": True})] == ["alpha"]
    assert [a["slug"] for a in _call(client, "nexus_agents_browse", {"framework": "langchain"})] == ["gamma"]
    assert len(_call(client, "nexus_agents_browse", {"limit": 1})) == 1


def test_search_hit_and_miss(client):
    assert [a["slug"] for a in _call(client, "nexus_agents_search", {"query": "scraper"})] == ["gamma"]
    assert _call(client, "nexus_agents_search", {"query": "nonexistent-zzz"}) == []


def test_info_returns_adapter_ref_for_runnable_agent(client):
    out = _call(client, "nexus_agents_info", {"category": "coding", "slug": "alpha"})
    assert out["slug"] == "alpha"
    assert out["runnable"] is True
    assert out["adapter_ref"] == "adapters/alpha/mcp.json"


def test_info_unknown_slug_returns_null(client):
    assert _call(client, "nexus_agents_info", {"category": "coding", "slug": "nope"}) is None


def test_unknown_tool(client):
    assert handle_tool(client, "bogus", {}) == "unknown tool: bogus"
