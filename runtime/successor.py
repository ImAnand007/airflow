from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from . import pinning
from .clipboard_shortcuts import normalized_keys
from .liveapps import app_exited
from .progress.messages import CHANGES_SCREEN

if TYPE_CHECKING:
    from .actions import Action
    from .snapshot import Snapshot
    from .target import Target

CLOSING_KEYS = frozenset(normalized_keys(keys) for keys in ("cmd+w", "cmd+shift+w", "cmd+alt+w", "cmd+q"))
CLOSE_BUTTON = "AXCloseButton"
DEFAULT_WAIT_IN_SECONDS = 1.0
OWN_CLOSING_IN_SECONDS = 3.0                 # a window that goes this soon after an action went because of it
POLL_IN_SECONDS = 0.05


@dataclass(frozen=True)
class _Last:
    """What the last action of the command means for the window it ran in."""
    acted_at: float = float("-inf")
    is_closing: bool = False                 # it asked for the window to close, so no other is due
    is_stopped: Callable[[], bool] = lambda: False


_LAST = _Last()
_IS_LEFT = False                             # the command closed the window and goes on in the app without one


def expect(action: Action, snapshot: Snapshot | None, is_stopped: Callable[[], bool]) -> None:
    """Note what the action about to run means for the window it runs in."""
    global _LAST
    if action.verb not in CHANGES_SCREEN:
        _LAST = replace(_LAST, is_stopped=is_stopped)
        return

    element = snapshot.get(action.target) if snapshot is not None and action.target is not None else None
    is_closing = (action.verb == "key" and normalized_keys(action.text or "") in CLOSING_KEYS
                  or action.verb == "tab" and action.text == "close"
                  or element is not None and element.subrole == CLOSE_BUTTON)
    _LAST = _Last(pinning.now(), is_closing, is_stopped)


def is_closing() -> bool:
    """Whether the last action of the command asked for its window or its app to close."""
    return _LAST.is_closing


def found() -> None:
    """The app of the command has a window."""
    global _IS_LEFT
    _IS_LEFT = False


def forget() -> None:
    """The command ended: what it did means nothing for the next one."""
    global _LAST
    _LAST = _Last()
    found()


def goes_on(reader: object, pinned: Target) -> bool:
    """Whether a command whose window went goes on in its app: the app shows its next window in time, the
    command closed the window itself, or there was none to begin with. A window the user closed ends it."""
    global _IS_LEFT
    has_none = pinned.window is None         # it began in an app without a window, so nobody closed one
    is_own = _IS_LEFT or has_none or pinning.now() - _LAST.acted_at < OWN_CLOSING_IN_SECONDS
    if not (_IS_LEFT or has_none) and _shows_the_next(reader, pinned):
        return True
    _IS_LEFT = is_own and _is_usable(reader, pinned)

    return _IS_LEFT


def _shows_the_next(reader: object, pinned: Target) -> bool:
    from .fast import config

    seconds = float((config().get("background") or {}).get("next_window_s", DEFAULT_WAIT_IN_SECONDS))
    deadline = pinning.now() + (0.0 if _LAST.is_closing else seconds)
    while pinning.now() < deadline and not _LAST.is_stopped() and not app_exited(reader, pinned.pid):
        reader.pump(POLL_IN_SECONDS)
        if pinned.is_alive(reader):
            return True

    return False


def _is_usable(reader: object, pinned: Target) -> bool:
    return not _LAST.is_stopped() and not app_exited(reader, pinned.pid) and pinned.in_front(reader)
