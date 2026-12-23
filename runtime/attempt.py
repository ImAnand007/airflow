from __future__ import annotations

from collections.abc import Callable
from functools import wraps
from typing import TYPE_CHECKING, Concatenate, Protocol

from .failuretrace import record
from .moving.rules import KEYS_SENT_HERE
from .result import FAILED, STOPPED, Result

if TYPE_CHECKING:
    from .actions import Action

BROKE = "this Mac failed while it did this ({kind}), so part of it may have happened: look before doing it again"
KEYS_GO_ELSEWHERE = ("it needs the window of the picture in front, with the point inside it and no dialog, menu or "
                     "text field that takes the keys")


class Doer(Protocol):
    dry_run: bool

    def _is_stopped(self) -> bool: ...


def costs_one_line[Host: Doer, **Given](
    run: Callable[Concatenate[Host, Action, Given], Result],
) -> Callable[Concatenate[Host, Action, Given], Result]:
    """Have whatever breaks around an action fail that action alone, and keep where it broke in the private log."""

    @wraps(run)
    def attempted(host: Host, action: Action, *given: Given.args, **named: Given.kwargs) -> Result:
        if action.verb in KEYS_SENT_HERE and named.get("moment") is None and not host.dry_run:
            return Result(FAILED, action.line(), KEYS_GO_ELSEWHERE)

        try:
            return run(host, action, *given, **named)
        except Exception as error:  # noqa: BLE001 - one action that breaks must not end the task
            record(action.verb, error)
            status = STOPPED if host._is_stopped() else FAILED

            return Result(status, action.line(), BROKE.format(kind=type(error).__name__))

    return attempted


def failed(action: Action, error: Exception) -> Result:
    """The result of an action whose own steps broke, with what broke for the planner and where for the private log."""
    record(action.verb, error)

    return Result(FAILED, action.line(), f"{type(error).__name__}: {error}")
