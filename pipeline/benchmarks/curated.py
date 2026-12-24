"""Hand-curated benchmark ingest.

Some anchored benchmarks (MLE-bench, WebArena, ...) have no stable
machine-readable leaderboard. For those a person records published results
in pipeline/benchmarks/curated/<slug>.json:

    {
      "benchmark": "WebArena",
      "max_score": 100,                      # scale of the raw scores
      "source_url": "https://webarena.dev/", # citation
      "as_of": "2026-06-08",
      "entries": [ {"key": "owner/repo", "score": 35.8} ]
    }

Raw scores are divided by max_score and clamped to [0, 1]. Malformed rows
are skipped; a missing file yields no entries. The shipped files start
empty: nothing is invented, entries are added only from published results.
"""

from __future__ import annotations

import json
from pathlib import Path

import httpx

from pipeline.benchmarks.base import BenchmarkEntry, BenchmarkScraper

CURATED_DIR = Path(__file__).parent / "curated"


def load_curated(path: Path) -> dict[str, BenchmarkEntry]:
    try:
        doc = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    if not isinstance(doc, dict):
        return {}
    max_score = doc.get("max_score", 100)
    if not isinstance(max_score, (int, float)) or max_score <= 0:
        return {}
    out: dict[str, BenchmarkEntry] = {}
    for row in doc.get("entries") or []:
        if not isinstance(row, dict):
            continue
        key, score = row.get("key"), row.get("score")
        if not isinstance(key, str) or not key:
            continue
        if isinstance(score, bool) or not isinstance(score, (int, float)):
            continue
        norm = max(0.0, min(1.0, score / max_score))
        prev = out.get(key)
        if prev is None or norm > prev.score:
            out[key] = BenchmarkEntry(
                score=norm,
                as_of=str(row.get("as_of") or doc.get("as_of") or ""),
                source_url=str(row.get("source_url") or doc.get("source_url") or ""),
            )
    return out


class _CuratedScraper(BenchmarkScraper):
    """Base for file-backed scrapers; subclasses set name + filename."""

    filename: str
    directory: Path = CURATED_DIR

    def fetch(self, client: httpx.Client) -> dict[str, BenchmarkEntry]:
        return load_curated(self.directory / self.filename)


class MLEBenchScraper(_CuratedScraper):
    name = "MLE-bench"
    filename = "mle_bench.json"


class WebArenaScraper(_CuratedScraper):
    name = "WebArena"
    filename = "webarena.json"
