"""SWE-bench Verified scraper.

Source: github.com/swe-bench/experiments (the official results repo).
Each system result lives under `evaluation/verified/<system>/results/`
with a metadata file that includes the model + agent harness and the
verified pass rate. We harvest those into BenchmarkEntry keyed by the
agent's catalog source (github owner/repo when the system name maps to
a recognizable agent project like aider, opendevin, sweagent).

Reality check: most SWE-bench entries on the public leaderboard list
a model name (e.g. "Claude 3.5 Sonnet + Agentless") rather than a repo,
so the mapping is necessarily fuzzy. We carry a hand-curated alias map
that resolves known system names to catalog GitHub repos. Adding a new
mapping is a one-line dict entry — no API call needed.

When the alias map misses, the entry is silently skipped (better to
under-report than to misattribute scores).
"""

from __future__ import annotations

import re
from datetime import UTC, datetime

import httpx

from pipeline.benchmarks.base import BenchmarkEntry, BenchmarkScraper

LEADERBOARD_URL = "https://www.swebench.com/"
EXPERIMENTS_API = (
    "https://api.github.com/repos/swe-bench/experiments/contents/evaluation/verified"
)

# Hand-curated mapping: leaderboard "system name" (lowercased) → catalog
# GitHub key (owner/repo). Loose match — substring containment works.
ALIAS_MAP: dict[str, str] = {
    "aider": "Aider-AI/aider",
    "opendevin": "All-Hands-AI/OpenHands",
    "openhands": "All-Hands-AI/OpenHands",
    "sweagent": "princeton-nlp/SWE-agent",
    "swe-agent": "princeton-nlp/SWE-agent",
    "agentless": "OpenAutoCoder/Agentless",
    "moatless": "aorwall/moatless-tools",
    "lingma": "alibaba/lingma-swe-gpt",
    "marscode": "marscode-team/marscode-agent",
    "autocoderover": "nus-apr/auto-code-rover",
}


def _resolve(system_name: str) -> str | None:
    """Map a leaderboard 'system' string to a catalog GitHub key."""
    lower = system_name.lower()
    for alias, key in ALIAS_MAP.items():
        if alias in lower:
            return key
    return None


VERIFIED_TOTAL = 500  # size of the SWE-bench Verified test set
RAW_BASE = (
    "https://raw.githubusercontent.com/swe-bench/experiments/main/evaluation/verified"
)


def parse_results(data: object) -> float | None:
    """Fraction of Verified instances resolved, from a results.json payload.

    Accepts {"resolved": [ids...]} (or an integer count); returns None when
    the payload has no usable resolved field.
    """
    if not isinstance(data, dict):
        return None
    resolved = data.get("resolved")
    if isinstance(resolved, list):
        return min(1.0, len(resolved) / VERIFIED_TOTAL)
    if isinstance(resolved, int) and not isinstance(resolved, bool) and resolved >= 0:
        return min(1.0, resolved / VERIFIED_TOTAL)
    return None


def _date_from_system(system: str, fallback: str) -> str:
    """Experiment dirs are prefixed YYYYMMDD_; use that as the as_of date."""
    m = re.match(r"(\d{4})(\d{2})(\d{2})_", system)
    return f"{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else fallback


class SWEBenchVerifiedScraper(BenchmarkScraper):
    name = "SWE-bench Verified"

    def fetch(self, client: httpx.Client) -> dict[str, BenchmarkEntry]:
        out: dict[str, BenchmarkEntry] = {}
        try:
            r = client.get(EXPERIMENTS_API, timeout=20)
            if r.status_code != 200:
                return out
            today = datetime.now(UTC).strftime("%Y-%m-%d")
            for entry in r.json():
                if entry.get("type") != "dir":
                    continue
                system = entry.get("name", "")
                key = _resolve(system)
                if not key:
                    continue
                # Only alias-matched systems are deep-fetched, which keeps
                # requests bounded (raw.githubusercontent, not the API).
                try:
                    rr = client.get(f"{RAW_BASE}/{system}/results/results.json", timeout=20)
                    if rr.status_code != 200:
                        continue
                    score = parse_results(rr.json())
                except Exception:
                    continue
                if score is None:
                    continue
                prev = out.get(key)
                # Several runs may map to one agent: keep the best score.
                if prev is None or score > prev.score:
                    out[key] = BenchmarkEntry(
                        score=score,
                        as_of=_date_from_system(system, today),
                        source_url=f"{LEADERBOARD_URL}#{system}",
                    )
        except Exception:
            return out
        return out
