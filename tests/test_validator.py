"""Tests for the onexus-agents-validate CLI."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from click.testing import CliRunner

from pipeline.validator import validate_submission as v

CATEGORY = "legal-research"


def _agent(**over) -> dict:
    data = {
        "slug": "demo-agent",
        "name": "Demo Agent",
        "tagline": "A demo agent used only in tests.",
        "category": CATEGORY,
        "tags": ["demo"],
        "author": {"type": "org", "handle": "demo", "url": "https://github.com/demo"},
        "source": {
            "primary": "github",
            "github": "demo/demo-agent",
            "huggingface": None,
            "homepage": None,
        },
        "license": "MIT",
        "metrics": {"stars": 1},
        "benchmarks": [],
        "runnable": False,
        "adapter_ref": None,
        "discovered_via": "auto",
        "first_seen_at": "2026-10-22T18:24:01Z",
        "last_refreshed_at": "2026-12-20T18:04:02Z",
    }
    data.update(over)
    return data


@pytest.fixture
def catalog(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "catalog"
    (root / CATEGORY).mkdir(parents=True)
    monkeypatch.setattr(v, "CATALOG_DIR", root)
    monkeypatch.setattr(v, "_valid_categories", lambda: {CATEGORY})
    return root


def _write(path: Path, data: dict) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))
    return path


def test_valid_file_exits_zero(catalog: Path) -> None:
    f = _write(catalog / CATEGORY / "demo-agent.json", _agent())
    result = CliRunner().invoke(v.main, [str(f)])
    assert result.exit_code == 0, result.output
    assert "ok" in result.output


def test_bad_entry_exits_non_zero(catalog: Path) -> None:
    # Filename does not match slug.
    f = _write(catalog / CATEGORY / "wrong-name.json", _agent())
    result = CliRunner().invoke(v.main, [str(f)])
    assert result.exit_code != 0
    assert "must match slug" in result.output


def test_schema_invalid_exits_non_zero(catalog: Path) -> None:
    f = _write(catalog / CATEGORY / "demo-agent.json", {"slug": "demo-agent"})
    result = CliRunner().invoke(v.main, [str(f)])
    assert result.exit_code != 0
    assert "schema invalid" in result.output


def test_invalid_json_exits_non_zero(catalog: Path) -> None:
    f = catalog / CATEGORY / "demo-agent.json"
    f.write_text("{not json")
    result = CliRunner().invoke(v.main, [str(f)])
    assert result.exit_code != 0


def test_whole_catalog_fails_when_one_entry_is_bad(catalog: Path) -> None:
    _write(catalog / CATEGORY / "demo-agent.json", _agent())
    _write(catalog / CATEGORY / "other.json", _agent(slug="mismatch"))
    result = CliRunner().invoke(v.main, [])
    assert result.exit_code != 0


def test_whole_catalog_valid_exits_zero(catalog: Path) -> None:
    _write(catalog / CATEGORY / "demo-agent.json", _agent())
    result = CliRunner().invoke(v.main, [])
    assert result.exit_code == 0, result.output


def test_underscore_dirs_and_files_are_skipped(catalog: Path) -> None:
    _write(catalog / CATEGORY / "demo-agent.json", _agent())
    # Not agent-shaped; would fail validation if it were picked up.
    _write(catalog / "_dropped" / "2026-05-30.json", {"dropped": ["x"]})
    _write(catalog / "_categories.json", {"categories": []})

    paths = v._expand(())
    assert [p.name for p in paths] == ["demo-agent.json"]

    result = CliRunner().invoke(v.main, [])
    assert result.exit_code == 0, result.output
    assert "_dropped" not in result.output


def test_underscore_dir_skipped_when_given_as_directory(catalog: Path) -> None:
    _write(catalog / CATEGORY / "demo-agent.json", _agent())
    _write(catalog / "_dropped" / "2026-05-30.json", {"dropped": ["x"]})
    result = CliRunner().invoke(v.main, [str(catalog)])
    assert result.exit_code == 0, result.output


def test_nothing_to_validate_exits_non_zero(catalog: Path) -> None:
    _write(catalog / "_dropped" / "2026-05-30.json", {"dropped": ["x"]})
    result = CliRunner().invoke(v.main, [])
    assert result.exit_code != 0
