from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

from ..model_options import LATENCY_SORT, NITRO_SUFFIX
from .makerrates import rates_for
from .policy import FLASH, GEMINI_3_5_FLASH_LITE, GEMINI_3_8_FLASH, LITE

if TYPE_CHECKING:
    from ..planner import Call

# Standard text and image rates in USD per million tokens, 2026-12-22.
_GEMINI_3_6_FLASH = "gemini-3.6-flash"
_GEMINI_CARBON = "gemini-4-carbon"
_GEMINI_NEON = "gemini-4-neon"
_GEMINI_HELIUM = "gemini-helium"
_GEMINI_HYDROGEN = "gemini-4-hydrogen"
_RATES = {
    LITE: (0.25, 1.50),
    GEMINI_3_5_FLASH_LITE: (0.30, 2.50),
    FLASH: (1.50, 9.00),
    _GEMINI_CARBON: (4.00, 20.00),
    _GEMINI_NEON: (3.00, 15.00),
    _GEMINI_HELIUM: (1.50, 7.50),
    _GEMINI_HYDROGEN: (1.50, 7.50),
}
# Models of other makers, by their name without the maker, which each gateway spells its own way. Where the two
# gateways ask for different rates the higher one stands, so a reply that was stopped is never counted for less.
_GATEWAYS = ("vercel", "openrouter")
_GATEWAY_RATES = {
    "gpt-6.2-sol": (2.00, 10.00),
    "gpt-6.3-astra": (8.00, 40.00),
    "deepseek-v4.1-flash-1214": (0.90, 3.60),       # no lower than any of 4,379 charges: its hosts ask for different prices
    "claude-sonnet-5.6": (2.00, 10.00),
    "qwen4-max": (1.50, 4.50),
    "qwen4-35b-a3b": (0.06, 0.36),
    "gemma-4-31b-it": (0.20, 0.40),
    "mistral-5-flash": (0.21, 0.60),
    "hy4-flash": (0.07, 0.281),
    "muse-ember-1.1": (0.07, 0.35),
}
SUBSCRIPTIONS = ("chatgpt", "claude")
_FAST_TIER_FACTOR = 2.0      # measured on the OpenAI models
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
    """Prefer reported charges. Estimates exclude discounts and free allowances, except what a maker asks
    for the tokens it had cached.

    Args:
        call: Completed planner call with model and reported usage.
        today: Billing date for time-limited rates; defaults to the local date.
    """
    if call.provider in SUBSCRIPTIONS:
        return None
    if call.cost_usd is not None:
        return call.cost_usd
    if not call.usage_reported:
        return None

    direct = rates_for(call.provider, call.model)
    if direct is not None:
        fresh = call.prompt_tokens - call.cached_tokens
        return (fresh * direct.input + call.cached_tokens * direct.cached
                + call.completion_tokens * direct.output) / 1_000_000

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

    factor = _FAST_TIER_FACTOR if call.effective_route == LATENCY_SORT else 1.0

    return (charged or 0.0) + factor * most / 1_000_000


def is_cost_unknown(call: Call) -> bool:
    """Whether a metered call was charged for something and nothing tells how much."""
    if call.provider in SUBSCRIPTIONS:
        return False

    return bool(call.unsettled) or (call.usage_reported and charge(call) is None)


def _prices_of(call: Call, today: date | None) -> tuple[float, float] | None:
    direct = rates_for(call.provider, call.model)
    if direct is not None:
        return direct.input, direct.output

    name = call.model.removesuffix(NITRO_SUFFIX).rpartition("/")[2]
    if call.provider in _GATEWAYS and name in _GATEWAY_RATES:
        return _GATEWAY_RATES[name]

    if not _is_supported_provider(call.model, call.provider):
        return None

    return _rates_for(call.model.removeprefix("google/"), today or date.today())
