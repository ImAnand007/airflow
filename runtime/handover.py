from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from . import pinning
from .progress.messages import CHANGES_SCREEN

if TYPE_CHECKING:
    from .actions import Action
    from .target import Target

LONGEST_OPENING_IN_SECONDS = 3.0     # an app that comes forward this soon after an action was opened by it


class FrontReader(Protocol):
    def actual_front(self) -> dict | None: ...


@dataclass(frozen=True)
class _Last:
    """The app the last action was done in, while it was the one in front."""
    pid: int | None = None
    acted_at: float = float("-inf")


_LAST = _Last()


def expect(action: Action, pinned: Target | None, reader: FrontReader) -> None:
    """Note the app the action about to run is done in, when the person is not working in another one."""
    global _LAST
    if action.verb not in CHANGES_SCREEN:
        return

    is_followed = pinned is not None and pinned.in_front(reader)
    _LAST = _Last(pinned.pid, pinning.now()) if is_followed else _Last()


def forget() -> None:
    """The command ended: what it did opens nothing for the next one."""
    global _LAST
    _LAST = _Last()


def opened_app(reader: FrontReader, pinned: Target) -> dict | None:
    """The app the last action brought to the front, such as the folder a button opens, or None."""
    if _LAST.pid != pinned.pid or pinning.now() - _LAST.acted_at > LONGEST_OPENING_IN_SECONDS:
        return None
    front = reader.actual_front()
    is_another = bool(front) and front.get("regular") and front.get("path") and front.get("pid") not in (None, pinned.pid)

    return front if is_another else None
