from __future__ import annotations

import pytest

from runtime.intelligence.pricing import charge, is_cost_unknown, settled
from runtime.planner import Call
from runtime.unsettled import Ceiling

MILLION_TOKENS = 1_000_000


def _call(provider: str, model: str, *, cached_tokens: int = 0) -> Call:
    return Call(provider=provider, model=model, prompt_tokens=MILLION_TOKENS, completion_tokens=MILLION_TOKENS,
                cached_tokens=cached_tokens, usage_reported=True)


@pytest.mark.parametrize(("provider", "model", "expected"), [
    ("anthropic", "claude-opus-5-5", 24.00),
    ("anthropic", "claude-opus-5", 30.00),
    ("anthropic", "claude-sonnet-5-6", 12.00),
    ("anthropic", "claude-haiku-4-5-20251001", 6.00),
    ("openai", "gpt-6.2-sol", 12.00),
    ("openai", "gpt-6.3-astra-2026-11-20", 48.00),
])
def test_a_model_used_from_its_own_maker_has_the_price_the_maker_publishes(
        provider: str, model: str, expected: float) -> None:
    assert charge(_call(provider, model)) == pytest.approx(expected)


def test_the_tokens_a_maker_had_cached_cost_what_it_asks_for_them() -> None:
    assert charge(_call("anthropic", "claude-opus-5-5", cached_tokens=MILLION_TOKENS)) == pytest.approx(20.20)


def test_a_stopped_reply_of_a_maker_counts_as_the_most_it_could_cost() -> None:
    stopped = Call(provider="openai", model="gpt-6.2-sol", unsettled=[Ceiling(MILLION_TOKENS, MILLION_TOKENS)])

    assert settled(stopped) == pytest.approx(12.00)


@pytest.mark.parametrize(("provider", "model"), [
    ("anthropic", "claude-tomorrow-9"), ("groq", "claude-opus-5-5"), ("openai", "gpt-6.2-sol-mini"),
])
def test_a_model_without_a_published_price_is_never_given_a_near_one(provider: str, model: str) -> None:
    call = _call(provider, model)

    assert charge(call) is None and is_cost_unknown(call)


def test_only_a_charged_call_can_have_an_unknown_cost() -> None:
    assert not is_cost_unknown(_call("anthropic", "claude-opus-5-5"))
    assert not is_cost_unknown(_call("claude", "claude-opus-5-5"))
    assert not is_cost_unknown(Call(provider="groq", model="any"))


def test_a_call_that_lost_the_price_of_one_reply_does_not_pass_for_its_whole_cost() -> None:
    retried = Call(provider="openrouter", model="any", cost_usd=0.01, unsettled=[Ceiling(1_000, 1_000)])

    assert charge(retried) == 0.01
    assert is_cost_unknown(retried)
