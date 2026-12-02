"""Stale entries drop after 28 consecutive failed refreshes; shorter outages never remove anything.

Each "night" runs the real `nightly.main` against an in-memory catalog. Only the
edges are stubbed: seed refresh (decides which entries refreshed), the catalog
read/write, the drop log, and the report. The failure counter and the drop
decision are the production code in `main`.
"""

from datetime import UTC, datetime, timedelta

import pytest
from click.testing import CliRunner

import pipeline.nightly as nightly
from pipeline.schema import Agent, CategoryIndex

THRESHOLD = 28


def _agent(slug: str, failures: int = 0) -> Agent:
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
                "stars": 1000,
                "forks": 100,
                "last_commit_at": (now - timedelta(days=3)).isoformat(),
                "first_commit_at": (now - timedelta(days=400)).isoformat(),
            },
            "discovered_via": "auto",
            "first_seen_at": now.isoformat(),
            "last_refreshed_at": now.isoformat(),
            "consecutive_refresh_failures": failures,
        }
    )


class Catalog:
    """Fake on-disk catalog plus a drop log, driving real `main` one night at a time."""

    def __init__(self, monkeypatch, tmp_path, agents: list[Agent]):
        self.disk: dict[tuple[str, str], Agent] = {(a.category, a.slug): a for a in agents}
        self.drop_log: list[dict[str, list[str]]] = []
        self.refreshed: set[str] = set()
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
        (tmp_path / "catalog").mkdir()
        monkeypatch.setattr(nightly, "CATALOG_DIR", tmp_path / "catalog")
        monkeypatch.setattr(nightly, "SEED_HEALTH", {"ok": 20, "failed": 0})
        monkeypatch.setattr(nightly, "load_categories", lambda: cats)
        monkeypatch.setattr(nightly, "_index_existing", lambda: dict(self.disk))
        monkeypatch.setattr(nightly, "_refresh_seeds", self._refresh_seeds)
        monkeypatch.setattr(nightly, "_enrich_benchmarks", lambda client, by_cat: None)
        monkeypatch.setattr(nightly, "_write_and_truncate", self._write)
        monkeypatch.setattr(nightly, "_record_drops", self._record)
        monkeypatch.setattr(nightly, "write_report", lambda *a, **k: tmp_path / "catalog" / "report.md")
        monkeypatch.setattr(nightly, "update_readme", lambda: False)

    def _refresh_seeds(self, client, cats, existing, by_cat, *, dry_run):
        # A refreshed entry comes back freshly built, so its counter is 0.
        for slug in self.refreshed:
            by_cat["coding"].append(_agent(slug))

    def _write(self, by_cat, categories, *, dry_run):
        self.disk = {(a.category, a.slug): a for agents in by_cat.values() for a in agents}
        return {}

    def _record(self, dropped):
        if any(dropped.values()):
            self.drop_log.append({c: list(s) for c, s in dropped.items()})

    def night(self, refreshed: set[str] = frozenset()) -> None:
        self.refreshed = set(refreshed)
        result = CliRunner().invoke(nightly.main, ["--seeds-only"])
        assert result.exit_code == 0, result.output

    def failures(self, slug: str) -> int:
        return self.disk[("coding", slug)].consecutive_refresh_failures

    def dropped_slugs(self) -> list[str]:
        return [s for entry in self.drop_log for slugs in entry.values() for s in slugs]


@pytest.fixture
def make(monkeypatch, tmp_path):
    return lambda agents: Catalog(monkeypatch, tmp_path, agents)


def test_threshold_is_28_nights():
    assert nightly.STALE_CLEANUP_THRESHOLD_DAYS == THRESHOLD


def test_entry_with_27_consecutive_failures_is_kept(make):
    cat = make([_agent("flaky")])
    for _ in range(THRESHOLD - 1):
        cat.night()
    assert ("coding", "flaky") in cat.disk
    assert cat.failures("flaky") == THRESHOLD - 1
    assert cat.dropped_slugs() == []


def test_entry_reaching_28_consecutive_failures_is_dropped_and_logged(make):
    cat = make([_agent("dead")])
    for _ in range(THRESHOLD - 1):
        cat.night()
    assert ("coding", "dead") in cat.disk
    cat.night()  # the 28th failed refresh
    assert ("coding", "dead") not in cat.disk
    assert cat.dropped_slugs() == ["dead"]
    assert cat.drop_log == [{"coding": ["dead"]}]


def test_a_success_resets_the_counter(make):
    cat = make([_agent("recovering", failures=20)])
    cat.night()
    assert cat.failures("recovering") == 21
    cat.night(refreshed={"recovering"})
    assert cat.failures("recovering") == 0


def test_a_run_of_27_failures_after_a_success_is_still_kept(make):
    cat = make([_agent("recovering")])
    for _ in range(THRESHOLD - 1):
        cat.night()
    cat.night(refreshed={"recovering"})  # outage ends one night before the drop
    for _ in range(THRESHOLD - 1):
        cat.night()
    assert ("coding", "recovering") in cat.disk
    assert cat.failures("recovering") == THRESHOLD - 1
    assert cat.dropped_slugs() == []


def test_a_short_outage_removes_nothing(make):
    cat = make([_agent("a"), _agent("b", failures=10), _agent("c", failures=26)])
    cat.night()  # c reaches 27, still kept
    cat.night(refreshed={"a", "b", "c"})
    assert set(cat.disk) == {("coding", s) for s in "abc"}
    assert all(cat.failures(s) == 0 for s in "abc")
    assert cat.dropped_slugs() == []


def test_only_the_entry_past_the_threshold_is_dropped(make):
    cat = make([_agent("old", failures=THRESHOLD - 1), _agent("young", failures=3)])
    cat.night()
    assert set(cat.disk) == {("coding", "young")}
    assert cat.failures("young") == 4
    assert cat.dropped_slugs() == ["old"]


def test_systemic_failure_counts_nothing_and_drops_nothing(make, monkeypatch):
    cat = make([_agent("old", failures=THRESHOLD - 1)])
    monkeypatch.setattr(nightly, "SEED_HEALTH", {"ok": 3, "failed": 17})
    cat.refreshed = set()
    result = CliRunner().invoke(nightly.main, ["--seeds-only"])
    assert result.exit_code != 0  # run goes red, but nothing is lost
    assert ("coding", "old") in cat.disk
    assert cat.failures("old") == THRESHOLD - 1
    assert cat.dropped_slugs() == []
