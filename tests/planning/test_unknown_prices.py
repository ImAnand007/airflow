from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest

from runtime.intelligence.budget import Allowance
from runtime.intelligence.policy import Policy
from runtime.intelligence.pricing import charge
from runtime.planner import BrainError, Call

UNKNOWN_VENDOR = "groq"
UNKNOWN_MODEL = "llama-3.3-70b"
PRICED_MODEL = "gemini-3.1-flash-lite"
MILLION_TOKENS = 1_000_000


def _call(provider: str, model: str) -> Call:
    return Call(provider=provider, model=model, prompt_tokens=MILLION_TOKENS,
                completion_tokens=MILLION_TOKENS, usage_reported=True)


def _allowance(tmp_path: Path, name: str) -> Allowance:
    return Allowance(tmp_path / name, lambda: datetime(2026, 12, 1, tzinfo=timezone.utc))


def test_a_new_vendors_model_is_unknown_cost() -> None:
    assert charge(_call(UNKNOWN_VENDOR, UNKNOWN_MODEL)) is None


def test_an_account_with_prices_keeps_its_estimate() -> None:
    assert charge(_call("gemini", PRICED_MODEL)) is not None
    assert charge(_call("vercel", "google/" + PRICED_MODEL)) is not None


def test_unknown_cost_pauses_calls_only_while_a_limit_is_set(tmp_path: Path) -> None:
    without_limit = _allowance(tmp_path, "free.sqlite3")
    month = without_limit.reserve(Policy())
    without_limit.settle(month, None)

    assert month is None and without_limit.reserve(Policy()) is None

    with_limit = _allowance(tmp_path, "limited.sqlite3")
    policy = Policy(limit_cents=50)
    reserved = with_limit.reserve(policy)
    with_limit.settle(reserved, None)

    with pytest.raises(BrainError):
        with_limit.reserve(policy)
