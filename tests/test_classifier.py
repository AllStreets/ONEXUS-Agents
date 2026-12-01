"""Offline tests for pipeline.classifier — the LLM call is always stubbed."""

from __future__ import annotations

import pytest

from pipeline import classifier
from pipeline.classifier import Classification
from pipeline.schema import Category, CategoryIndex


@pytest.fixture
def categories() -> CategoryIndex:
    return CategoryIndex(
        version=1,
        updated_at="2026-01-01",
        categories=[
            Category(
                slug="coding",
                name="Coding",
                description="Coding agents",
                seed_keywords=["pair programmer", "code review", "refactor"],
            ),
            Category(
                slug="web-dev",
                name="Web dev",
                description="Web development agents",
                seed_keywords=["nextjs", "tailwind", "frontend"],
            ),
        ],
    )


@pytest.fixture
def llm(monkeypatch):
    """Replace classify_openai with a stub that records calls."""
    calls: list[str] = []
    result = {"value": Classification("web-dev", 0.65, "openai: stub")}

    def fake(text, cats):
        calls.append(text)
        return result["value"]

    monkeypatch.setattr(classifier, "classify_openai", fake)
    fake.calls = calls
    fake.result = result
    return fake


STRONG = "An agent for code review and refactor work"
WEAK_CODING = "Your AI pair programmer, built with a lovely UI"
NONE = "A tool for baking sourdough bread"


def test_classify_strong_keyword_skips_llm(categories, llm):
    result = classifier.classify(STRONG, categories)
    assert result.category == "coding"
    assert result.reason == "keyword"
    assert llm.calls == []


def test_classify_no_keyword_calls_llm(categories, llm):
    result = classifier.classify(NONE, categories)
    assert llm.calls == [NONE]
    assert result.category == "web-dev"
    assert result.reason == "openai: stub"


def test_classify_single_keyword_is_below_threshold_and_calls_llm(categories, llm):
    classifier.classify(WEAK_CODING, categories)
    assert len(llm.calls) == 1


def test_hint_tier1_strong_keyword_wins_over_hint(categories, llm):
    result = classifier.classify_with_hint(STRONG, categories, "web-dev")
    assert result.category == "coding"
    assert llm.calls == []


def test_hint_tier2_single_matching_keyword_trusts_hint(categories, llm):
    result = classifier.classify_with_hint(WEAK_CODING, categories, "coding")
    assert result.category == "coding"
    assert result.confidence == 0.4
    assert "weak" in result.reason
    assert llm.calls == []


def test_hint_tier3_no_support_for_hint_escalates_to_llm(categories, llm):
    # One hit, but for a category other than the hint.
    result = classifier.classify_with_hint(WEAK_CODING, categories, "web-dev")
    assert len(llm.calls) == 1
    assert result.category == "web-dev"
    assert result.reason == "openai: stub"


def test_hint_unknown_slug_escalates_to_llm(categories, llm):
    classifier.classify_with_hint(NONE, categories, "no-such-category")
    assert len(llm.calls) == 1


def test_invalid_slug_from_llm_returns_none(categories, monkeypatch):
    """Exercise the real classify_openai with a stubbed OpenAI client."""
    import sys
    import types

    class _Msg:
        content = "not-a-real-slug"

    class _Choice:
        message = _Msg()

    class _Completions:
        def create(self, **kwargs):
            assert kwargs["model"] == "gpt-5.4-mini"
            return types.SimpleNamespace(choices=[_Choice()])

    class _Client:
        def __init__(self, api_key):
            self.chat = types.SimpleNamespace(completions=_Completions())

    fake_module = types.ModuleType("openai")
    fake_module.OpenAI = _Client
    monkeypatch.setitem(sys.modules, "openai", fake_module)
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")

    result = classifier.classify(NONE, categories)
    assert result.category is None
    assert "invalid slug" in result.reason


def test_missing_api_key_returns_none_without_network(categories, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    result = classifier.classify(NONE, categories)
    assert result.category is None
    assert "no OPENAI_API_KEY" in result.reason
