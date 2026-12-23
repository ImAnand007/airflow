from __future__ import annotations

from collections.abc import Callable
from functools import wraps
from typing import Protocol

from .errors import BrainError
from .failuretrace import record
from .goingon import broke_reason
from .live_types import LiveReport
from .mishaps import attempt
from .stopflag import StopFlag


class Hands(Protocol):
    stop: StopFlag


class Live(Protocol):
    ex: Hands

    def cancel(self) -> None: ...

    def notify(self, kind: str, **told: object) -> None: ...


def ends_with_a_word[Command: Live](
    finish: Callable[[Command, str, str, float | None], LiveReport],
) -> Callable[..., LiveReport]:
    """Have a command that a fault of this Mac ended be let go of and told to the person, ready for the next one.

    One that was stopped has nothing to tell: the person ended it.
    """

    @wraps(finish)
    def finished(live: Command, text: str, lang: str, t_end: float | None = None) -> LiveReport:
        try:
            return finish(live, text, lang, t_end)
        except BrainError:
            raise
        except Exception as error:  # noqa: BLE001 - a command that breaks must not take the next one with it
            record("command", error)
            is_stopped = live.ex.stop.is_set()
            reason = "" if is_stopped else broke_reason(lang)
            if not is_stopped:
                live.notify("error", message=reason)
            attempt("command", live.cancel)
            if not is_stopped:
                live.notify("state", value="idle", failed=True)

            return LiveReport(lang=lang, error=reason)

    return finished
