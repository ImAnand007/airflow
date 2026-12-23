from __future__ import annotations

from contextlib import AbstractContextManager
from typing import Protocol

from .. import keys
from ..actions import Action
from ..repeated import Reader, run_times
from ..result import DONE, FAILED, STALE, STOPPED, TIMED, Result
from ..snapshot import Snapshot
from .rules import KEYS_SENT_HERE, place_of

WINDOW_CHANGED = "the window changed since the picture was taken"


class Moment(Protocol):
    unmet: str

    def is_same_window(self) -> bool: ...

    def arrive(self) -> bool: ...

    def steer(self, host: Host, action: Action, snapshot: Snapshot) -> Result: ...


class Host(Protocol):
    reader: Reader
    point_origin: list[float] | None

    def focus_acting(self) -> AbstractContextManager[object]: ...

    def _press(self, combo: str) -> bool: ...

    def _click(self, x: float, y: float, count: int = 1, button: str = "left", settle_s: float = 0.0) -> bool: ...


def send(host: Host, action: Action, snapshot: Snapshot, moment: Moment) -> Result:
    """Send one key or one click of a timed series at its moment, or the keys that steer what moves to its points: only the window and the stop are looked at.

    What may take this path was decided before (runtime/moving/rules.py).
    """
    line = action.line()
    if not moment.is_same_window():
        return Result(STALE, line, WINDOW_CHANGED)
    if not moment.arrive():
        return Result(STALE, line, moment.unmet) if moment.unmet else Result(STOPPED, line)

    with host.focus_acting():
        if action.verb in KEYS_SENT_HERE:
            return moment.steer(host, action, snapshot)

        return _send_key(host, action) if action.verb == "key" else _send_click(host, action, snapshot)


def _send_key(host: Host, action: Action) -> Result:
    try:
        return run_times(host.reader, action, lambda: Result(
            DONE if host._press(action.text or "") else STOPPED, action.line(), fallback=TIMED))
    except keys.KeyError_ as error:
        return Result(FAILED, action.line(), str(error))


def _send_click(host: Host, action: Action, snapshot: Snapshot) -> Result:
    place = place_of(action, snapshot.get(action.target), host.point_origin)
    if place is None:
        return Result(FAILED, action.line(), "the point is outside the surface")

    was_sent = host._click(*place, count=2 if action.verb == "open" else 1, settle_s=0.0)

    return Result(DONE if was_sent else STOPPED, action.line(), "clicked on the point", fallback=TIMED)
