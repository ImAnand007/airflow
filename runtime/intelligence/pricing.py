from __future__ import annotations

from datetime import date

from ..planner import Call
from .policy import FLASH, GEMINI_3_5_FLASH_LITE, GEMINI_3_8_FLASH, LITE

# Standard text and image rates in USD per million tokens, 2026-12-19.
_GEMINI_3_6_FLASH = "gemini-3.6-flash"
_GEMINI_CARBON = "gemini-4-carbon"
_GEMINI_NEON = "gemini-4-neon"
_GEMINI_HELIUM = "gemini-helium"
_RATES = {
    LITE: (0.25, 1.50),
    GEMINI_3_5_FLASH_LITE: (0.30, 2.50),
    FLASH: (1.50, 9.00),
    _GEMINI_CARBON: (4.00, 20.00),
    _GEMINI_NEON: (3.00, 15.00),
    _GEMINI_HELIUM: (1.50, 7.50),
}
_GEMINI_FLASH_LAUNCH_RATES = (0.75, 3.75)
_GEMINI_FLASH_STANDARD_RATES = (1.50, 7.50)
_GEMINI_FLASH_PRICE_CHANGE_DATE = date(2027, 1, 1)
_TRANSITIONAL_FLASH_MODELS = (GEMINI_3_8_FLASH, _GEMINI_3_6_FLASH)


def _rates_for(model: str, today: date) -> tuple[float, float] | None:
    if model in _TRANSITIONAL_FLASH_MODELS:
        return (
            _GEMINI_FLASH_LAUNCH_RATES
            if today < _GEMINI_FLASH_PRICE_CHANGE_DATE
            else _GEMINI_FLASH_STANDARD_RATES
        )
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
    if not call.usage_reported:
        return None

    prices = _prices_of(call, today)
    if prices is None:
        return None

    return (call.prompt_tokens * prices[0] + call.completion_tokens * prices[1]) / 1_000_000


def settled(call: Call, today: date | None = None) -> float | None:
    """What a turn counts against the monthly limit, None when nothing bounds it.

    A request whose usage never came, such as a reply that was stopped, counts as the most it could have cost.

    Args:
        call: Planner call that ended, however it ended.
        today: Billing date for time-limited rates; defaults to the local date.
    """
    charged = charge(call, today)
    prices = _prices_of(call, today)
    is_bounded = all(request.completion_tokens is not None for request in call.unsettled)
    if not call.unsettled or prices is None or not is_bounded:
        return charged

    most = sum(request.prompt_tokens * prices[0] + request.completion_tokens * prices[1] for request in call.unsettled)

    return (charged or 0.0) + most / 1_000_000


def _prices_of(call: Call, today: date | None) -> tuple[float, float] | None:
    if not _is_supported_provider(call.model, call.provider):
        return None

    return _rates_for(call.model.removeprefix("google/"), today or date.today())
