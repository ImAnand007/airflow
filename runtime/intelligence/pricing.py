from __future__ import annotations

from datetime import date

from ..planner import Call
from .policy import FLASH, GEMINI_3_5_FLASH_LITE, GEMINI_3_8_FLASH, LITE

# Standard text and image rates in USD per million tokens, 2026-12-19.
_RATES = {
    LITE: (0.25, 1.50),
    GEMINI_3_5_FLASH_LITE: (0.30, 2.50),
    FLASH: (1.50, 9.00),
}
_GEMINI_3_8_LAUNCH_RATES = (0.75, 3.75)
_GEMINI_3_8_STANDARD_RATES = (1.50, 7.50)
_GEMINI_3_8_PRICE_CHANGE_DATE = date(2027, 1, 1)


def _rates_for(model: str, today: date) -> tuple[float, float] | None:
    if model == GEMINI_3_8_FLASH:
        return _GEMINI_3_8_LAUNCH_RATES if today < _GEMINI_3_8_PRICE_CHANGE_DATE else _GEMINI_3_8_STANDARD_RATES
    return _RATES.get(model)


def _is_supported_provider(model: str, provider: str) -> bool:
    if model.startswith("google/"):
        return provider in ("vercel", "openrouter")
    return provider == "gemini"


def charge(call: Call, today: date | None = None) -> float | None:
    """Prefer reported charges. Estimates exclude discounts and free allowances.

    Args:
        call: Completed planner call with model and reported usage.
        today: Billing date for time-limited rates; defaults to the local date.
    """
    if call.provider in ("chatgpt", "claude"):
        return None
    if call.cost_usd is not None:
        return call.cost_usd
    if not call.usage_reported or not _is_supported_provider(call.model, call.provider):
        return None

    prices = _rates_for(call.model.removeprefix("google/"), today or date.today())
    if not prices:
        return None

    return (call.prompt_tokens * prices[0] + call.completion_tokens * prices[1]) / 1_000_000
