"""An agent-submission issue body becomes a schema-valid catalog entry, or is rejected.

The bodies below follow the layout GitHub renders from
.github/ISSUE_TEMPLATE/agent-submission.yml. Only the edges are stubbed: the
GitHub/Hugging Face metadata fetch and the catalog directory. Parsing, entry
building, the schema and the validator are the production code.
"""

from datetime import UTC, datetime

import pytest
import yaml
from click.testing import CliRunner

import pipeline.budget as budget
import pipeline.from_submission as from_submission
import pipeline.validator.validate_submission as validator
from pipeline.crawlers import github as gh
from pipeline.crawlers import huggingface as hf
from pipeline.paths import ROOT
from pipeline.store import load_agent_file

RECORDED_BODY = """### Source

github

### Repository (owner/name) or model id

octo-org/Demo_Agent

### Category

coding

### Tagline (optional)

_No response_

### Runnable via MCP?

no

### Acknowledgements

- [X] I am the maintainer, or this is a public project I have no ownership claim over.
- [X] I have read the project's license is one this catalog accepts."""

# What pipeline.crawlers.github.fetch_repo returns for a healthy repo.
GITHUB_META = {
    "stars": 1234,
    "license": "Apache-2.0",
    "homepage": "https://demo.example.org",
    "default_branch": "main",
    "last_commit_at": datetime(2026, 12, 1, tzinfo=UTC),
    "first_commit_at": datetime(2025, 3, 4, tzinfo=UTC),
    "description": "A pair programmer that reads your repository.",
    "owner_type": "organization",
    "owner_html_url": "https://github.com/octo-org",
    "topics": ["cli", "python"],
    "html_url": "https://github.com/octo-org/Demo_Agent",
    "forks": 56,
    "watchers": 7,
    "open_issues": 8,
    "archived": False,
    "is_fork": False,
    "is_template": False,
}

# What pipeline.crawlers.huggingface.fetch_model returns for a healthy model.
HF_META = {
    "stars": 42,
    "downloads_30d": 9000,
    "license": "mit",
    "last_commit_at": datetime(2026, 11, 2, tzinfo=UTC),
    "first_commit_at": datetime(2026, 1, 5, tzinfo=UTC),
    "tags": ["text-generation"],
    "html_url": "https://huggingface.co/octo-org/Demo-Model",
    "pipeline_tag": "text-generation",
    "library_name": "transformers",
}


class Submission:
    """Run the real CLI against a temporary catalog with a stubbed metadata fetch."""

    def __init__(self, monkeypatch, tmp_path):
        self.tmp_path = tmp_path
        self.catalog = tmp_path / "catalog"
        self.summary = tmp_path / "summary.md"
        self.fetched: list[tuple[str, str]] = []
        self.github_meta: dict | None = GITHUB_META
        self.hf_meta: dict | None = HF_META
        monkeypatch.setattr(from_submission, "CATALOG_DIR", self.catalog)
        monkeypatch.setattr(validator, "CATALOG_DIR", self.catalog)
        monkeypatch.setattr(gh, "fetch_repo", self._fetch_repo)
        monkeypatch.setattr(hf, "fetch_model", self._fetch_model)
        # main() installs a process-wide API budget; put the old one back afterwards.
        monkeypatch.setattr(budget, "_BUDGET", budget._BUDGET)

    def _fetch_repo(self, client, full_name):
        self.fetched.append(("github", full_name))
        return self.github_meta

    def _fetch_model(self, client, model_id):
        self.fetched.append(("huggingface", model_id))
        return self.hf_meta

    def run(self, body: str):
        issue = self.tmp_path / "issue-body.md"
        issue.write_text(body, newline="")
        return CliRunner().invoke(
            from_submission.main,
            ["--issue-body-file", str(issue), "--output-summary-file", str(self.summary)],
        )

    def entries(self) -> list:
        return sorted(self.catalog.rglob("*.json"))


@pytest.fixture
def submission(monkeypatch, tmp_path):
    return Submission(monkeypatch, tmp_path)


def _body(**changes: str) -> str:
    """The recorded body with one or more field values replaced."""
    labels = {
        "source": "Source",
        "repo": "Repository (owner/name) or model id",
        "category": "Category",
        "tagline": "Tagline (optional)",
        "runnable": "Runnable via MCP?",
    }
    originals = from_submission._parse_form(RECORDED_BODY)
    body = RECORDED_BODY
    for key, value in changes.items():
        label = labels[key]
        old = originals[label.lower()] or "_No response_"
        section = f"### {label}\n\n{old}"
        assert section in body, section
        body = body.replace(section, f"### {label}\n\n{value}")
    return body


def _assert_schema_valid(path):
    """Load through the schema, then run the check the workflow runs next."""
    agent = load_agent_file(path)
    assert validator._validate_one(path, validator._valid_categories()) == []
    return agent


def test_recorded_body_headings_match_the_issue_form():
    template = yaml.safe_load(
        (ROOT / ".github" / "ISSUE_TEMPLATE" / "agent-submission.yml").read_text()
    )
    labels = [
        field["attributes"]["label"].lower()
        for field in template["body"]
        if field["type"] != "markdown"
    ]
    assert list(from_submission._parse_form(RECORDED_BODY)) == labels


@pytest.mark.parametrize("newline", ["\n", "\r\n"], ids=["lf", "crlf"])
def test_well_formed_body_yields_a_schema_valid_entry(submission, newline):
    result = submission.run(RECORDED_BODY.replace("\n", newline))

    assert result.exit_code == 0, result.output
    assert submission.fetched == [("github", "octo-org/Demo_Agent")]
    path = submission.catalog / "coding" / "demo-agent.json"
    assert submission.entries() == [path]

    agent = _assert_schema_valid(path)
    assert agent.slug == "demo-agent"
    assert agent.category == "coding"
    assert agent.source.github == "octo-org/Demo_Agent"
    assert agent.author.type == "org"
    assert agent.discovered_via == "submission"
    assert agent.tagline == GITHUB_META["description"]
    assert agent.license == "Apache-2.0"
    assert agent.metrics.stars == 1234
    assert agent.metrics.last_commit_at == GITHUB_META["last_commit_at"]
    assert agent.runnable is False
    assert agent.adapter_ref is None
    assert "catalog/coding/demo-agent.json" in submission.summary.read_text()


def test_tagline_and_mcp_answer_are_applied(submission):
    result = submission.run(_body(tagline="Reviews pull requests.", runnable="yes (mcp/stdio)"))

    assert result.exit_code == 0, result.output
    agent = _assert_schema_valid(submission.entries()[0])
    assert agent.tagline == "Reviews pull requests."
    assert agent.runnable is True
    assert agent.adapter_ref == "mcp/stdio"


def test_huggingface_body_yields_a_schema_valid_entry(submission):
    result = submission.run(_body(source="huggingface", repo="octo-org/Demo-Model"))

    assert result.exit_code == 0, result.output
    assert submission.fetched == [("huggingface", "octo-org/Demo-Model")]
    agent = _assert_schema_valid(submission.catalog / "coding" / "demo-model.json")
    assert agent.source.huggingface == "octo-org/Demo-Model"
    assert agent.source.github is None
    assert agent.metrics.downloads_30d == 9000
    assert agent.discovered_via == "submission"


@pytest.mark.parametrize(
    ("body", "message"),
    [
        pytest.param("", "missing required field", id="empty"),
        pytest.param(
            "Please add octo-org/Demo_Agent to coding.",
            "missing required field",
            id="free-text",
        ),
        pytest.param(
            RECORDED_BODY.replace("### ", "## "), "missing required field", id="wrong-heading-level"
        ),
        pytest.param(_body(source="_No response_"), "missing required field", id="no-source"),
        pytest.param(_body(repo="_No response_"), "missing required field", id="no-repo"),
        pytest.param(_body(category="_No response_"), "missing required field", id="no-category"),
        pytest.param(_body(category="underwater-basketry"), "invalid category", id="bad-category"),
        pytest.param(_body(category="../../etc"), "invalid category", id="path-as-category"),
        pytest.param(_body(source="gitlab"), "unknown source", id="bad-source"),
    ],
)
def test_malformed_body_is_rejected(submission, body, message):
    result = submission.run(body)

    assert result.exit_code == 1, result.output
    assert message in result.output
    assert submission.fetched == []
    assert submission.entries() == []
    assert not submission.summary.exists()


@pytest.mark.parametrize("source", ["github", "huggingface"])
def test_repo_with_no_metadata_is_rejected(submission, source):
    submission.github_meta = submission.hf_meta = None

    result = submission.run(_body(source=source))

    assert result.exit_code == 1, result.output
    assert f"could not fetch {source} metadata" in result.output
    assert submission.entries() == []
    assert not submission.summary.exists()


def test_existing_entry_is_not_overwritten(submission):
    existing = submission.catalog / "coding" / "demo-agent.json"
    existing.parent.mkdir(parents=True)
    existing.write_text("seeded entry\n")

    result = submission.run(RECORDED_BODY)

    assert result.exit_code == 1, result.output
    assert "already exists" in result.output
    assert existing.read_text() == "seeded entry\n"
    assert not submission.summary.exists()
