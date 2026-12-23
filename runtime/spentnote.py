from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING

from .wiretypes import Spent

if TYPE_CHECKING:
    from .live_types import LiveReport


def ending_fields(report: LiveReport) -> dict[str, Spent | bool]:
    """What the state that ends a command says of it: its cloud calls, and that it failed when it did."""
    return {**spent_fields(report), **({"failed": True} if report.error else {})}


def spent_fields(report: LiveReport) -> dict[str, Spent]:
    """What the state that ends a command says of its cloud calls, nothing for one solved on this Mac."""
    calls = [call for call in report.brain_calls if "charge_usd" in call]
    if not calls:
        return {}

    model = Counter(str(call["model"]) for call in calls).most_common(1)[0][0]
    charges = [call["charge_usd"] for call in calls if call["charge_usd"] is not None]
    is_unknown = any(call["is_cost_unknown"] for call in calls)

    return {"spent": Spent(model, round(sum(charges), 6) if charges else None, True if is_unknown else None)}
