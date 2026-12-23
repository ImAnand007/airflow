from __future__ import annotations

import re
from typing import NamedTuple


class Rates(NamedTuple):
    input: float
    output: float
    cached: float


# What the makers ask on their own API, in USD per million tokens of standard service, read on 2026-12-23 at
# platform.claude.com/docs/en/about-claude/pricing and developers.openai.com/api/docs/pricing.
_BY_PROVIDER: dict[str, dict[str, Rates]] = {
    "anthropic": {
        "claude-fable-5-2": Rates(8.00, 40.00, 0.20),
        "claude-fable-5-1": Rates(10.00, 50.00, 0.25),
        "claude-fable-5": Rates(10.00, 50.00, 1.00),
        "claude-opus-5-6": Rates(4.00, 20.00, 0.20),
        "claude-opus-5-5": Rates(4.00, 20.00, 0.20),
        "claude-opus-5": Rates(5.00, 25.00, 0.50),
        "claude-opus-4-8": Rates(5.00, 25.00, 0.50),
        "claude-opus-4-7": Rates(5.00, 25.00, 0.50),
        "claude-opus-4-6": Rates(5.00, 25.00, 0.50),
        "claude-opus-4-5": Rates(5.00, 25.00, 0.50),
        "claude-sonnet-5-6": Rates(2.00, 10.00, 0.10),
        "claude-sonnet-5-5": Rates(2.00, 10.00, 0.10),
        "claude-sonnet-5": Rates(2.00, 10.00, 0.20),
        "claude-sonnet-4-6": Rates(3.00, 15.00, 0.30),
        "claude-haiku-5-5": Rates(0.10, 0.50, 0.01),
        "claude-haiku-4-5": Rates(1.00, 5.00, 0.10),
    },
    "openai": {
        "gpt-6.3-astra": Rates(8.00, 40.00, 0.40),
        "gpt-6.2-astra": Rates(8.00, 40.00, 0.40),
        "gpt-6-astra": Rates(10.00, 50.00, 1.00),
        "gpt-6.2-sol": Rates(2.00, 10.00, 0.10),
        "gpt-6.1-sol": Rates(2.00, 10.00, 0.10),
        "gpt-6-sol": Rates(2.00, 10.00, 0.20),
        "gpt-6.1-terra": Rates(1.00, 5.00, 0.05),
        "gpt-6-luna": Rates(0.10, 0.50, 0.01),
    },
}
_RELEASE_DATE = re.compile(r"-\d{4}-?\d{2}-?\d{2}$")


def rates_for(provider: str, model: str) -> Rates | None:
    """What the model's own maker asks for it, None for a provider or a model without a known price."""
    return _BY_PROVIDER.get(provider, {}).get(_RELEASE_DATE.sub("", model))
