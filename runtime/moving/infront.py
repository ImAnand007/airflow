from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from ..perception.schema import Region, View
from ..steering.eyes import Eyes
from ..steering.steering import Surface
from .identity import SameWindow

if TYPE_CHECKING:
    from ..picturebudget import PictureContext
    from ..picturescreen import PictureScreen


@dataclass(frozen=True)
class InFront:
    screen: PictureScreen
    context: PictureContext
    view: View
    window: SameWindow

    def surface(self, clock: Callable[[], float], frame: Region) -> Surface:
        """The part of the window something is steered in."""
        return Surface(Eyes(self.screen, self.view.number, self.view.frame, clock), self.window, frame)
