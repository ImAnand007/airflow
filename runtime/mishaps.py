from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from .errors import BrainError
from .failuretrace import record

if TYPE_CHECKING:
    from .actions import Action
    from .result import Result

MOST_REPLIES_CUT = 3                 # in a row, with no line read of any: another one would end the same way
REPLY_CUT = ("reply   -> this Mac failed while it read the lines of the reply, so nothing after what is told above "
             "ran. Go on from what the screen shows now.")

NOT_SEEN = "this Mac failed right after it, so what it did was not looked at"


@dataclass
class Mishaps:
    """Keeps a fault of this Mac from ending a request: it costs one line, and the planner is told so."""

    history: list[str]
    has_cut_the_reply: bool = field(default=False, init=False)     # whether the lines of this reply ended in one
    _replies_cut: int = field(default=0, init=False)
    _last_ran: Result | None = field(default=None, init=False)
    _told_before_it: int = field(default=0, init=False)

    def lines(self, plan: Iterator[Action]) -> Iterator[Action]:
        """The lines of a reply, which ends where reading the next one fails for a reason that is not the planner's."""
        self.has_cut_the_reply = False
        while True:
            try:
                action = next(plan, None)
            except BrainError:
                raise
            except Exception as error:  # noqa: BLE001 - whatever breaks here costs the rest of one reply
                record("reply", error)
                self._replies_cut += 1
                if self._replies_cut >= MOST_REPLIES_CUT:
                    raise
                self.has_cut_the_reply = True
                self.history.append(REPLY_CUT)
                return

            if action is None:
                return
            self._replies_cut = 0
            yield action

    def ran(self, result: Result) -> Result:
        """Take in what a line came to, before anything that may fail is done with it."""
        self._last_ran, self._told_before_it = result, len(self.history)

        return result

    def told(self) -> list[str]:
        """What the planner was told, and the last line that ran when a fault kept it from being told."""
        last = self._last_ran
        if last is None or any(line.startswith(last.action) for line in self.history[self._told_before_it:]):
            return list(self.history)

        return [*self.history, f"{last.action}   -> {last.status}: {NOT_SEEN}"]


def attempt(part: str, call: Callable[[], object]) -> None:
    """Do something that a request can end well without, and write down why when it cannot be done."""
    try:
        call()
    except Exception as error:  # noqa: BLE001 - it is no reason to lose what the request did
        record(part, error)
