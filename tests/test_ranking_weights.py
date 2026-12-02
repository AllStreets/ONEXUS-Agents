"""Pin the published ranking numbers so a silent edit to pipeline/ranking.py fails a test.

The expected values below are the README tables ("With benchmark anchor" and
"Without benchmark anchor") and the prose under them.
"""

from datetime import UTC, datetime, timedelta

import pytest

import pipeline.ranking as ranking
from pipeline.ranking import (
    AGE_CAP_DAYS,
    ARCHIVED_PENALTY,
    RECENCY_HALF_LIFE_DAYS,
    TEMPLATE_PENALTY,
    WEIGHTS_BENCH,
    WEIGHTS_NO_BENCH,
    age_score,
    penalty_multiplier,
    rank_category,
    recency_score,
)
from pipeline.schema import Agent, Category, Metrics

README_WEIGHTS_BENCH = {
    "benchmark": 0.30,
    "quality": 0.15,
    "stars": 0.15,
    "recency": 0.13,
    "downloads": 0.10,
    "forks": 0.07,
    "runnable": 0.05,
    "age": 0.05,
}

README_WEIGHTS_NO_BENCH = {
    "quality": 0.23,
    "stars": 0.22,
    "recency": 0.20,
    "downloads": 0.15,
    "forks": 0.10,
    "runnable": 0.05,
    "age": 0.05,
}

NOW = datetime(2026, 12, 1, tzinfo=UTC)


def _agent(slug: str, **metrics) -> Agent:
    base = {
        "stars": 1000,
        "forks": 100,
        "last_commit_at": (NOW - timedelta(days=3)).isoformat(),
        "first_commit_at": (NOW - timedelta(days=400)).isoformat(),
    }
    base.update(metrics)
    return Agent.model_validate(
        {
            "slug": slug,
            "name": slug,
            "tagline": "An agent that does real work.",
            "category": "coding",
            "author": {"type": "user", "handle": "someone", "url": "https://github.com/someone"},
            "source": {"primary": "github", "github": f"someone/{slug}"},
            "license": "MIT",
            "metrics": base,
            "discovered_via": "auto",
            "first_seen_at": NOW.isoformat(),
            "last_refreshed_at": NOW.isoformat(),
        }
    )


def _category() -> Category:
    return Category.model_validate(
        {
            "slug": "coding",
            "name": "Coding",
            "description": "Coding agents",
            "seed_keywords": ["coding agent"],
            "github_search_queries": ["topic:coding-agent"],
        }
    )


def test_weight_schedules_sum_to_one():
    assert sum(WEIGHTS_BENCH.values()) == pytest.approx(1.0)
    assert sum(WEIGHTS_NO_BENCH.values()) == pytest.approx(1.0)


def test_weights_match_the_readme_tables():
    assert WEIGHTS_BENCH == pytest.approx(README_WEIGHTS_BENCH)
    assert WEIGHTS_NO_BENCH == pytest.approx(README_WEIGHTS_NO_BENCH)
    assert set(WEIGHTS_BENCH) == set(README_WEIGHTS_BENCH)
    assert set(WEIGHTS_NO_BENCH) == set(README_WEIGHTS_NO_BENCH)


def test_published_constants():
    assert RECENCY_HALF_LIFE_DAYS == 90
    assert AGE_CAP_DAYS == 730
    assert ARCHIVED_PENALTY == 0.5
    assert TEMPLATE_PENALTY == 0.8


def test_recency_halves_every_90_days():
    fresh = recency_score(NOW, NOW)
    assert fresh == pytest.approx(1.0)
    assert recency_score(NOW - timedelta(days=90), NOW) == pytest.approx(fresh / 2)
    assert recency_score(NOW - timedelta(days=180), NOW) == pytest.approx(fresh / 4)
    assert recency_score(None, NOW) == 0.0


def test_age_caps_at_730_days():
    assert age_score(NOW - timedelta(days=365), NOW) == pytest.approx(0.5)
    assert age_score(NOW - timedelta(days=730), NOW) == pytest.approx(1.0)
    assert age_score(NOW - timedelta(days=5000), NOW) == 1.0
    assert age_score(None, NOW) == 0.0


def test_penalty_multipliers():
    assert penalty_multiplier(Metrics()) == 1.0
    assert penalty_multiplier(Metrics(archived=True)) == pytest.approx(0.5)
    assert penalty_multiplier(Metrics(is_template=True)) == pytest.approx(0.8)
    assert penalty_multiplier(Metrics(archived=True, is_template=True)) == pytest.approx(0.4)


@pytest.mark.parametrize(
    ("flags", "factor"),
    [({"archived": True}, 0.5), ({"is_template": True}, 0.8), ({"archived": True, "is_template": True}, 0.4)],
)
def test_penalties_multiply_the_composite(monkeypatch, flags, factor):
    # Hold the quality sub-score fixed so only the multiplier differs.
    monkeypatch.setattr(ranking, "quality_score", lambda m: 0.5)
    plain = rank_category([_agent("plain")], _category(), NOW)[0].composite_score
    penalised = rank_category([_agent("penalised", **flags)], _category(), NOW)[0].composite_score
    assert plain > 0
    assert penalised == pytest.approx(plain * factor, abs=1e-3)


def test_archived_5k_star_repo_ranks_below_live_1k_star_repo():
    ranked = rank_category(
        [_agent("archived-big", stars=5000, forks=500, archived=True), _agent("live-small", stars=1000, forks=100)],
        _category(),
        NOW,
    )
    assert [a.slug for a in ranked] == ["live-small", "archived-big"]
    assert ranked[0].composite_score > ranked[1].composite_score
