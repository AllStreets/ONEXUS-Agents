import json

import httpx

from pipeline.benchmarks import registry
from pipeline.benchmarks.curated import MLEBenchScraper, WebArenaScraper, load_curated
from pipeline.benchmarks.swe_bench import SWEBenchVerifiedScraper, parse_results

LISTING = [
    {"type": "dir", "name": "20240620_sweagent_claude3.5sonnet"},
    {"type": "dir", "name": "20240901_aider_x"},
    {"type": "dir", "name": "20240101_unknown_system"},
    {"type": "dir", "name": "20240801_openhands_bad"},
    {"type": "file", "name": "README.md"},
]
RESULTS = {
    "20240620_sweagent_claude3.5sonnet": {"resolved": [f"i{n}" for n in range(184)]},
    "20240901_aider_x": {"resolved": [f"i{n}" for n in range(100)]},
    "20240801_openhands_bad": {"unexpected": 1},
}


def handler(request: httpx.Request) -> httpx.Response:
    url = str(request.url)
    if url.startswith("https://api.github.com"):
        return httpx.Response(200, json=LISTING)
    for system, body in RESULTS.items():
        if f"/{system}/results/results.json" in url:
            return httpx.Response(200, json=body)
    return httpx.Response(404)


def test_swe_bench_scores_come_from_results():
    with httpx.Client(transport=httpx.MockTransport(handler)) as c:
        out = SWEBenchVerifiedScraper().fetch(c)
    assert set(out) == {"princeton-nlp/SWE-agent", "Aider-AI/aider"}
    assert out["princeton-nlp/SWE-agent"].score == 184 / 500
    assert out["Aider-AI/aider"].score == 0.2
    assert out["princeton-nlp/SWE-agent"].as_of == "2024-06-20"
    assert "20240620_sweagent" in out["princeton-nlp/SWE-agent"].source_url


def test_parse_results_edges():
    assert parse_results({"resolved": []}) == 0.0
    assert parse_results({"resolved": 250}) == 0.5
    assert parse_results([]) is None
    assert parse_results({}) is None


def test_curated_ingest(tmp_path):
    p = tmp_path / "x.json"
    p.write_text(json.dumps({
        "max_score": 100, "source_url": "https://e.x/", "as_of": "2026-01-02",
        "entries": [
            {"key": "a/b", "score": 35.8},
            {"key": "a/b", "score": 20},
            {"key": "c/d", "score": 150},
            {"key": "bad", "score": "x"},
            {"score": 1},
        ],
    }))
    out = load_curated(p)
    assert set(out) == {"a/b", "c/d"}
    assert out["a/b"].score == 0.358
    assert out["c/d"].score == 1.0
    assert out["a/b"].as_of == "2026-01-02"
    assert load_curated(tmp_path / "missing.json") == {}


def test_curated_scrapers_registered_and_use_directory(tmp_path):
    for cls, fname in ((MLEBenchScraper, "mle_bench.json"), (WebArenaScraper, "webarena.json")):
        assert registry.get(cls.name) is cls
        (tmp_path / fname).write_text(json.dumps(
            {"max_score": 100, "entries": [{"key": "o/r", "score": 50}]}))
        cls.directory = tmp_path
        try:
            assert cls().fetch(None)["o/r"].score == 0.5
        finally:
            del cls.directory
    assert registry.get("swe-bench verified") is SWEBenchVerifiedScraper


def test_shipped_curated_files_parse():
    assert MLEBenchScraper().fetch(None) == {}
    assert WebArenaScraper().fetch(None) == {}
