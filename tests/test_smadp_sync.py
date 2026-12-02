"""to_smadp_profile maps a catalog Agent to a SMADP _unverified profile seed."""

from datetime import UTC, datetime

from pipeline.schema import Agent
from pipeline.smadp_sync import to_smadp_profile


def _agent(author_type="user", **overrides):
    now = datetime(2026, 1, 1, tzinfo=UTC).isoformat()
    raw = {
        "slug": "demo-agent",
        "name": "Demo Agent",
        "tagline": "A helpful tool.",
        "category": "coding",
        "tags": ["cli", "python"],
        "author": {
            "type": author_type,
            "handle": "someone",
            "url": "https://github.com/someone",
        },
        "source": {"primary": "github", "github": "someone/demo-agent"},
        "license": "MIT",
        "metrics": {"stars": 10, "frameworks": ["langchain"]},
        "benchmarks": [],
        "runnable": False,
        "composite_score": 0.64,
        "discovered_via": "seed",
        "first_seen_at": now,
        "last_refreshed_at": now,
    }
    raw.update(overrides)
    return Agent.model_validate(raw)


def test_vendor_type_maps_user_to_individual_and_org_to_org():
    user = to_smadp_profile(_agent("user"))
    org = to_smadp_profile(_agent("org"))
    assert user["vendor"]["type"] == "individual"
    assert org["vendor"]["type"] == "org"
    assert user["vendor"]["handle"] == "someone"
    assert user["vendor"]["url"].startswith("https://github.com/someone")


def test_identity_fields_come_from_the_entry():
    profile = to_smadp_profile(_agent())
    assert profile["schema_version"] == "1.1"
    assert profile["source_type"] == "open-source"
    assert profile["slug"] == "demo-agent"
    assert profile["name"] == "Demo Agent"
    assert profile["homepage"] == "https://github.com/someone/demo-agent"
    assert profile["repo_url"] == "https://github.com/someone/demo-agent"


def test_safety_fields_are_left_empty():
    profile = to_smadp_profile(_agent())
    for key in ("capabilities", "io_surfaces", "concurrency_model",
                "permissions_requested", "sandboxing"):
        assert profile[key] == {}, key
    for key in ("data_classes_touched", "evidence_refs", "pairings"):
        assert profile[key] == [], key


def test_provenance_and_score():
    profile = to_smadp_profile(_agent())
    assert profile["evidence_level"] == "unverified-profile"
    assert profile["composite_score"] == 0.64
    onexus = profile["onexus"]
    assert isinstance(onexus, dict)
    assert onexus["source_github"] == "someone/demo-agent"
    assert onexus["author_handle"] == "someone"
    assert onexus["sourced_from"] == "ONEXUS-Agents"
    assert onexus["source_catalog_url"].endswith("/catalog/coding/demo-agent")
    assert profile["verification"]["status"] == "unverified"


def test_two_calls_are_equal_apart_from_timestamps():
    agent = _agent()
    a = to_smadp_profile(agent)
    b = to_smadp_profile(agent)
    for p in (a, b):
        p["verification"].pop("verified_at")
        p["onexus"].pop("synced_at")
    assert a == b
