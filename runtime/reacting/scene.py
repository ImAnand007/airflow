from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from ..steering.field import differs
from .limits import MOST_DRAWN_ANEW

if TYPE_CHECKING:
    from ..steering.enums import Outcome
    from ..steering.schema import Look


@dataclass
class Scene:
    take: Callable[[], Look | None]
    ask: Callable[[], Outcome | None]        # the app itself, whether its window is still the one in front
    ended: Outcome | None = field(default=None, init=False)
    _last: Look | None = field(default=None, init=False)

    def look(self) -> Look | None:
        """Look again. When much was drawn anew, a click may have led to another page, so the app is asked at once."""
        look, before = self.take(), self._last
        if look is None:
            return None

        if before is not None and differs(before.colors, look.colors).mean() > MOST_DRAWN_ANEW:
            self.ended = self.ended or self.ask()
        self._last = look

        return look
