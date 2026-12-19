from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass

from . import privacy
from .snapshot import Element, Snapshot
from .lang import fold
from .routing import Request, Target


MAXIMUM_AGE_IN_SECONDS = 20


@dataclass(frozen=True)
class Page:
    snapshot: Snapshot
    url: str | None
    window_number: int | None

    def identity(self) -> int | None:
        """Keep no address, app content or window name in conversational state."""
        bundle = self.snapshot.app.get("bundle_id")
        process = self.snapshot.app.get("pid")
        if not self.url or not bundle or not process or self.window_number is None:
            return None
        if privacy.is_private(self.url, bundle):
            return None

        binding = self.snapshot.binding
        if binding is None or binding.window is None or binding.page is None:
            return None

        try:
            return hash((process, bundle, self.window_number, self.url, binding))
        except TypeError:
            return None


@dataclass(frozen=True)
class LastButton:
    page: int
    button: int
    at: float


def _identity(button: Element) -> int:
    return hash((button.role, button.subrole, button.label, button.region, tuple(button.frame or ())))


def _visible(page: Page, button: Element) -> bool:
    if button.kind != "button" or not button.enabled or button.offscreen or button.secure or button.seen:
        return False
    if button.leaves or button.href or not button.label:
        return False
    if button.in_web:
        return True
    if page.snapshot.scope == "sheet":
        return True
    return not page.url and button.subrole != "AXCloseButton"


class Activity:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._previous: LastButton | None = None

    def clear(self) -> None:
        """Forget the last named button after a different request or a failed action."""
        self._previous = None

    def remember(self, page: Page, button: Element) -> None:
        """Remember only a short-lived fingerprint of a non-private page button."""
        self.clear()
        if not button.in_web or not button.frame:
            return
        place = page.identity()
        if place is not None:
            self._previous = LastButton(place, _identity(button), self._clock())

    def candidates(self, page: Page, request: Request) -> list[Element]:
        """Reacquire a button by its name or the preceding request, never by an old ID."""
        visible = [button for button in page.snapshot.elements if _visible(page, button)]
        if request.target is not Target.PREVIOUS:
            return [button for button in visible if fold(button.label.strip()) in request.labels]

        previous = self._previous
        self.clear()
        if previous is None or self._clock() - previous.at > MAXIMUM_AGE_IN_SECONDS:
            return []
        if page.identity() != previous.page:
            return []
        return [button for button in visible if button.in_web and _identity(button) == previous.button]
