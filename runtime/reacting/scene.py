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
    _before: Look | None = field(default=None, init=False)        # a click whose page was not asked about yet
    _last: Look | None = field(default=None, init=False)

    def clicked(self) -> None:
        """Note a click, which may lead to another page."""
        self._before = self._last

    def look(self) -> Look | None:
        """Look again; when much was drawn anew since a click, the app is asked at once, and once for each click."""
        look, before = self.take(), self._before
        if look is None:
            return None

        self._last = look
        if before is not None and differs(before.colors, look.colors).mean() > MOST_DRAWN_ANEW:
            self.ended, self._before = self.ended or self.ask(), None

        return look
