from __future__ import annotations

from ..planner import Call
from .policy import FLASH, LITE

# Standard text and image rates in USD per million tokens, 2026-12-18.
_RATES = {LITE: (0.25, 1.50), FLASH: (1.50, 9.00)}


def charge(call: Call) -> float | None:
    """Prefer reported charges. Estimates exclude discounts and free allowances."""
    if call.provider in ("chatgpt", "claude"):
        return None
    if call.cost_usd is not None:
        return call.cost_usd

    prices = _RATES.get(call.model.removeprefix("google/"))
    if not prices or not call.usage_reported:
        return None

    return (call.prompt_tokens * prices[0] + call.completion_tokens * prices[1]) / 1_000_000
