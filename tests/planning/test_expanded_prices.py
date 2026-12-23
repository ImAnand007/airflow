from __future__ import annotations

from datetime import date

import pytest

from runtime.intelligence.pricing import charge
from runtime.planner import Call

CARBON = "gemini-4-carbon"
NEON = "gemini-4-neon"
HELIUM = "gemini-helium"
FLASH_3_6 = "gemini-3.6-flash"
BILLING_DATE = date(2026, 12, 19)


@pytest.mark.parametrize(("provider", "model", "expected"), [
    ("gemini", CARBON, 24.00),
    ("gemini", NEON, 18.00),
    ("gemini", HELIUM, 9.00),
    ("vercel", "google/" + CARBON, 24.00),
    ("vercel", "google/" + NEON, 18.00),
    ("vercel", "google/" + HELIUM, 9.00),
    ("openrouter", "google/" + CARBON, 24.00),
    ("openrouter", "google/" + NEON, 18.00),
    ("openrouter", "google/" + HELIUM, 9.00),
])
def test_new_gemini_models_use_direct_and_prefixed_estimates(
    provider: str, model: str, expected: float,
) -> None:
    call = Call(
        provider=provider, model=model, prompt_tokens=1_000_000, completion_tokens=1_000_000,
        usage_reported=True,
    )

    assert charge(call, BILLING_DATE) == pytest.approx(expected)


@pytest.mark.parametrize(("today", "expected"), [
    (date(2026, 12, 30), 4.50),
    (date(2026, 12, 31), 4.50),
    (date(2027, 1, 1), 9.00),
    (date(2027, 1, 2), 9.00),
])
@pytest.mark.parametrize(("provider", "model"), [
    ("gemini", FLASH_3_6),
    ("vercel", "google/" + FLASH_3_6),
    ("openrouter", "google/" + FLASH_3_6),
])
def test_gemini_3_6_flash_changes_price_on_the_transition_date(
    provider: str, model: str, today: date, expected: float,
) -> None:
    call = Call(
        provider=provider, model=model, prompt_tokens=1_000_000, completion_tokens=1_000_000,
        usage_reported=True,
    )

    assert charge(call, today) == pytest.approx(expected)


@pytest.mark.parametrize(("provider", "model", "expected"), [
    ("openrouter", "openai/gpt-6.2-sol", 12.00),
    ("openrouter", "openai/gpt-6.3-astra", 48.00),
    ("openrouter", "mistralai/mistral-5-flash:nitro", 0.81),
    ("vercel", "mistral/mistral-5-flash", 0.81),
    ("openrouter", "google/gemma-4-31b-it:nitro", 0.60),
    ("vercel", "alibaba/qwen4-max", 6.00),
    ("gemini", "gemini-4-hydrogen", 9.00),
    ("openai", "gpt-6.2-sol", None),
])
def test_a_model_of_any_maker_has_the_price_of_the_gateway_that_serves_it(
    provider: str, model: str, expected: float | None,
) -> None:
    call = Call(provider=provider, model=model, prompt_tokens=1_000_000, completion_tokens=1_000_000,
                usage_reported=True)

    assert charge(call, BILLING_DATE) == (None if expected is None else pytest.approx(expected))


def test_new_model_prefers_reported_cost_over_estimated_rates() -> None:
    call = Call(
        provider="gemini", model=CARBON, prompt_tokens=1_000_000, completion_tokens=1_000_000,
        cost_usd=0.125, usage_reported=True,
    )

    assert charge(call, BILLING_DATE) == 0.125


@pytest.mark.parametrize(("provider", "model"), [
    ("vercel", CARBON), ("openrouter", NEON), ("gemini", "google/" + HELIUM),
    ("vercel", FLASH_3_6), ("openrouter", "gemini-3.6-flash"), ("gemini", "google/" + FLASH_3_6),
])
def test_new_models_reject_the_wrong_provider(provider: str, model: str) -> None:
    call = Call(
        provider=provider, model=model, prompt_tokens=1_000_000, completion_tokens=1_000_000,
        usage_reported=True,
    )

    assert charge(call, BILLING_DATE) is None
