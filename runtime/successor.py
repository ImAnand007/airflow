from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from . import pinning
from .clipboard_shortcuts import normalized_keys
from .liveapps import app_exited

if TYPE_CHECKING:
    from .actions import Action
    from .snapshot import Snapshot
    from .target import Target

CLOSING_KEYS = frozenset(normalized_keys(keys) for keys in ("cmd+w", "cmd+shift+w", "cmd+alt+w", "cmd+q"))
CLOSE_BUTTON = "AXCloseButton"
DEFAULT_WAIT_IN_SECONDS = 3.0
POLL_IN_SECONDS = 0.05


@dataclass(frozen=True)
class _Expected:
    is_closing: bool = False                 # the last action asked for the window to close, so no other is due
    is_stopped: Callable[[], bool] = lambda: False


_EXPECTED = _Expected()


def expect(action: Action, snapshot: Snapshot | None, is_stopped: Callable[[], bool]) -> None:
    """Note what the action about to run means for the window it runs in."""
    global _EXPECTED
    element = snapshot.get(action.target) if snapshot is not None and action.target is not None else None
    is_closing = (action.verb == "key" and normalized_keys(action.text or "") in CLOSING_KEYS
                  or action.verb == "tab" and action.text == "close"
                  or element is not None and element.subrole == CLOSE_BUTTON)
    _EXPECTED = _Expected(is_closing, is_stopped)


def is_shown(reader: object, pinned: Target) -> bool:
    """Whether an app whose window just went puts up its next one in time: a chooser that opens a document."""
    from .fast import config

    seconds = float((config().get("background") or {}).get("next_window_s", DEFAULT_WAIT_IN_SECONDS))
    deadline = pinning.now() + (0.0 if _EXPECTED.is_closing else seconds)
    while pinning.now() < deadline and not _EXPECTED.is_stopped() and not app_exited(reader, pinned.pid):
        reader.pump(POLL_IN_SECONDS)
        if pinned.is_alive(reader):
            return True

    return False
