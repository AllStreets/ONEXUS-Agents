"""Direct tests for `detect_frameworks`: tags, taglines, README markers, conservative cases."""

import pytest

from pipeline.frameworks import detect_frameworks


def test_tag_match_is_case_insensitive():
    assert detect_frameworks(tags=["LangChain"]) == ["langchain"]


@pytest.mark.parametrize(
    ("tagline", "expected"),
    [
        ("Built on Model Context Protocol", ["mcp"]),
        ("a CrewAI crew", ["crewai"]),
    ],
)
def test_tagline_match(tagline, expected):
    assert detect_frameworks(tagline=tagline) == expected


@pytest.mark.parametrize(
    ("readme", "expected"),
    [
        ("from langchain_core import x", ["langchain"]),
        ("import dspy", ["dspy"]),
        ('{ "mcpServers": {} }', ["mcp"]),
    ],
)
def test_readme_marker_match(readme, expected):
    assert detect_frameworks(readme=readme) == expected


def test_result_is_sorted_and_unique_when_several_match():
    result = detect_frameworks(
        tags=["mcp", "MCP", "langchain", "dspy"],
        tagline="A LangChain tool on the Model Context Protocol",
        readme="import dspy\nfrom langchain_core import x",
    )
    assert result == ["dspy", "langchain", "mcp"]
    assert result == sorted(set(result))


def test_no_input_gives_empty_list():
    assert detect_frameworks() == []


def test_empty_inputs_give_empty_list():
    assert detect_frameworks(tags=[], tagline="", readme="") == []


def test_non_string_tags_are_ignored():
    assert detect_frameworks(tags=[None, 3]) == []
    assert detect_frameworks(tags=[None, 3, "dspy"]) == ["dspy"]


@pytest.mark.parametrize("tagline", ["made with anthropic", "powered by Claude", "anthropic", "claude"])
def test_bare_anthropic_or_claude_tagline_is_not_the_sdk(tagline):
    assert "anthropic-sdk" not in detect_frameworks(tagline=tagline)


def test_plain_prose_about_transformers_is_not_the_framework():
    assert "transformers" not in detect_frameworks(
        tagline="a tool for reading transformers in a power grid"
    )
