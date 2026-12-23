from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from ..actionwords import COLORS
from .limits import MOST_TIMES

if TYPE_CHECKING:
    from ..actions import Action


@dataclass(frozen=True)
class Order:
    color: str                       # that one surface has to turn; empty for things that come at any place
    times: int


def order_of(action: Action) -> Order:
    """What a line that hits asks for, `hit #N x y green times 5`: once for a color, as many as come for things."""
    words = (action.text or "").split()
    color = words[0] if words and words[0] in COLORS else ""
    times = int(words[-1]) if words and words[-1].isdigit() else 0

    return Order(color, max(1, min(times or (1 if color else MOST_TIMES), MOST_TIMES)))
