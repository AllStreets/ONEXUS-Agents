"""The per-run API budget: spend, exhaustion, the permissive default and env caps."""

import pytest

from pipeline import budget
from pipeline.budget import APIBudget, from_env, get_budget, set_budget


@pytest.fixture(autouse=True)
def _isolate(monkeypatch):
    monkeypatch.setattr(budget, "_BUDGET", None)
    for name in ("GH_PAT", "ONEXUS_GH_BUDGET", "ONEXUS_HF_BUDGET"):
        monkeypatch.delenv(name, raising=False)


def test_gh_spend_decrements_only_gh():
    b = APIBudget(gh_remaining=3, hf_remaining=5)
    assert b.can_spend("gh")
    assert b.spend("gh") is True
    assert (b.gh_remaining, b.hf_remaining) == (2, 5)


def test_hf_spend_decrements_only_hf():
    b = APIBudget(gh_remaining=3, hf_remaining=5)
    assert b.can_spend("hf")
    assert b.spend("hf") is True
    assert (b.gh_remaining, b.hf_remaining) == (3, 4)


@pytest.mark.parametrize("kind", ["gh", "hf"])
@pytest.mark.parametrize("start", [0, -2])
def test_exhausted_counter_refuses_and_is_unchanged(kind, start):
    b = APIBudget(gh_remaining=start, hf_remaining=start)
    assert b.can_spend(kind) is False
    assert b.spend(kind) is False
    assert (b.gh_remaining, b.hf_remaining) == (start, start)


def test_last_unit_is_spendable_then_exhausted():
    b = APIBudget(gh_remaining=1, hf_remaining=1)
    assert b.spend("gh") is True
    assert b.can_spend("gh") is False
    assert b.spend("gh") is False
    assert b.gh_remaining == 0


def test_unknown_kind_always_allowed_and_changes_nothing():
    b = APIBudget(gh_remaining=0, hf_remaining=0)
    assert b.can_spend("other") is True
    assert b.spend("other") is True
    assert (b.gh_remaining, b.hf_remaining) == (0, 0)


def test_get_budget_unset_is_permissive_default():
    b = get_budget()
    assert b.gh_remaining >= 10**9
    assert b.hf_remaining >= 10**9
    assert b.can_spend("gh") and b.can_spend("hf")


def test_set_budget_then_get_budget_returns_same_object():
    b = APIBudget(gh_remaining=1, hf_remaining=2)
    set_budget(b)
    assert get_budget() is b


def test_from_env_defaults():
    b = from_env()
    assert (b.gh_remaining, b.hf_remaining) == (12000, 5000)


def test_from_env_pat_raises_gh_default(monkeypatch):
    monkeypatch.setenv("GH_PAT", "token")
    b = from_env()
    assert (b.gh_remaining, b.hf_remaining) == (30000, 5000)


def test_from_env_overrides(monkeypatch):
    monkeypatch.setenv("GH_PAT", "token")
    monkeypatch.setenv("ONEXUS_GH_BUDGET", "7")
    monkeypatch.setenv("ONEXUS_HF_BUDGET", "9")
    b = from_env()
    assert (b.gh_remaining, b.hf_remaining) == (7, 9)
