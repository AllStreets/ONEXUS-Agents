"""The featured cap and the tail-quality threshold in `_write_and_truncate`.

Ranking is stubbed to fixed scores so each entry's rank and score are known.
The truncation, the drop list and the `_dropped/<date>.json` log are the
production code in `pipeline.nightly`.
"""

import json
from datetime import UTC, datetime, timedelta

import pytest

import pipeline.nightly as nightly
from pipeline.schema import Agent, CategoryIndex

FEATURED = 3

# slug -> composite score. Ranks 1-3 are featured; 4-7 are past the cap.
SCORES = {
    "feat-1": 0.90,
    "feat-2": 0.80,
    "feat-3": 0.70,
    "tail-good": 0.50,
    "tail-edge": 0.20,  # exactly the threshold: kept
    "tail-low": 0.19,  # just below: dropped
    "tail-zero": 0.0,  # dropped
}


def _agent(slug: str) -> Agent:
    now = datetime.now(UTC)
    return Agent.model_validate(
        {
            "slug": slug,
            "name": slug,
            "tagline": "An agent that does real work.",
            "category": "coding",
            "author": {"type": "user", "handle": "someone", "url": "https://github.com/someone"},
            "source": {"primary": "github", "github": f"someone/{slug}"},
            "license": "MIT",
            "metrics": {
                "stars": 10,
                "forks": 1,
                "last_commit_at": (now - timedelta(days=3)).isoformat(),
                "first_commit_at": (now - timedelta(days=400)).isoformat(),
            },
            "discovered_via": "auto",
            "first_seen_at": now.isoformat(),
            "last_refreshed_at": now.isoformat(),
        }
    )


@pytest.fixture
def run(monkeypatch, tmp_path):
    cats = CategoryIndex.model_validate(
        {
            "version": 1,
            "updated_at": "2026-01-01",
            "categories": [
                {
                    "slug": "coding",
                    "name": "Coding",
                    "description": "Coding agents",
                    "seed_keywords": ["coding agent"],
                    "github_search_queries": ["topic:coding-agent"],
                }
            ],
        }
    )
    written: list[str] = []

    def fake_rank(agents, category, now=None):
        for a in agents:
            a.composite_score = SCORES[a.slug]
        agents.sort(key=lambda a: a.composite_score, reverse=True)
        for i, a in enumerate(agents, start=1):
            a.rank_in_category = i
        return agents

    monkeypatch.setattr(nightly, "CATALOG_DIR", tmp_path / "catalog")
    monkeypatch.setattr(nightly, "DROPPED_DIR", tmp_path / "catalog" / "_dropped")
    monkeypatch.setattr(nightly, "FEATURED_CAP", FEATURED)
    monkeypatch.setattr(nightly, "PER_CATEGORY_FEATURED_CAP", {})
    monkeypatch.setattr(nightly, "rank_category", fake_rank)
    monkeypatch.setattr(nightly, "write_agent", lambda a: written.append(a.slug))

    def go():
        by_cat = {"coding": [_agent(s) for s in reversed(list(SCORES))]}
        dropped = nightly._write_and_truncate(by_cat, cats, dry_run=False)
        return dropped, written

    return go


def test_below_threshold_entries_are_logged_in_dropped_file(run, tmp_path):
    dropped, _ = run()
    assert sorted(dropped["coding"]) == ["tail-low", "tail-zero"]

    out = nightly._record_drops(dropped)

    today = datetime.now(UTC).strftime("%Y-%m-%d")
    assert out == tmp_path / "catalog" / "_dropped" / f"{today}.json"
    payload = json.loads(out.read_text())
    assert sorted(payload["dropped"]["coding"]) == ["tail-low", "tail-zero"]
    assert "generated_at" in payload


def test_entries_past_cap_above_threshold_are_kept(run):
    dropped, written = run()
    # Past the cap (rank 4 and 5) and at or above 0.20: kept, not dropped.
    assert "tail-good" in written
    assert "tail-edge" in written
    assert "tail-good" not in dropped["coding"]
    assert "tail-edge" not in dropped["coding"]
    # Featured entries are kept too.
    assert {"feat-1", "feat-2", "feat-3"} <= set(written)
    # Below-threshold entries are not written.
    assert "tail-low" not in written
    assert "tail-zero" not in written


def test_nothing_dropped_means_no_dropped_file(tmp_path, monkeypatch):
    monkeypatch.setattr(nightly, "DROPPED_DIR", tmp_path / "_dropped")
    assert nightly._record_drops({"coding": []}) is None
    assert not (tmp_path / "_dropped").exists()
