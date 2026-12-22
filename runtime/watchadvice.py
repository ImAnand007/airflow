from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from math import inf

SET_UP_NOW = ("Use the wait: if what you will do then needs something that is not open or not filled in yet, open it and "
              "fill it in now, all but its last button, and then wait again where the news will show. Do now also any part "
              "that already happened.")
LOOK_ELSEWHERE = ("No new text has shown here for {seconds} s. If the news would show in another place, or only once this "
                  "page loads again, go there or load it again now, in a new tab if a form is filled in here, and then wait "
                  "again.")
QUIET_SECONDS = 30.0


class WatchNote(str):
    """The note of a watch, with what the planner is told to do in it: no text of a page can hold that."""

    advice: str
    is_quiet: bool

    def __new__(cls, text: str, advice: str, *, is_quiet: bool = False) -> WatchNote:
        """Join the note, which is data, with the advice, which goes after the command.

        Args:
            text: What the watch has seen.
            advice: What the planner is told to do in it.
            is_quiet: Whether the turn brings no news: no words came or went and there is nothing to set up.
        """
        note = super().__new__(cls, text)
        note.advice, note.is_quiet = advice, is_quiet

        return note


class Advice:
    def __init__(self, clock: Callable[[], float]) -> None:
        """Tell the planner now and then what it can do while it waits."""
        self._clock = clock
        self._told_at_s = -inf
        self._current = ""
        self._has_used_the_wait = False

    def acted(self) -> None:
        """Take in that the planner did something on the Mac while on watch."""
        self._has_used_the_wait = True
        self._told_at_s = self._clock()

    def told(self) -> None:
        """Take in that the planner answered a turn: a read of the screen alone does not count as telling it."""
        if self._current:
            self._told_at_s, self._current = self._clock(), ""

    def current(self, quiet_for_s: float) -> str:
        """What to tell the planner on this turn, or an empty text: at most one thing, and not on every turn.

        Args:
            quiet_for_s: The seconds since a text last appeared on the screen or the task acted.
        """
        self._current = self._due(quiet_for_s) if self._clock() - self._told_at_s >= QUIET_SECONDS else ""

        return self._current

    def _due(self, quiet_for_s: float) -> str:
        if quiet_for_s >= QUIET_SECONDS:
            return LOOK_ELSEWHERE.format(seconds=int(quiet_for_s))

        return "" if self._has_used_the_wait else SET_UP_NOW


def hint(notes: Sequence[str] | None) -> str:
    """What the watch of a task tells the planner to do on this turn, or an empty text."""
    return next((note.advice for note in notes or () if isinstance(note, WatchNote)), "")


def is_on(notes: Iterable[str] | None) -> bool:
    """Whether the turn is one of a task on watch."""
    return any(isinstance(note, WatchNote) for note in notes or ())


def is_quiet(notes: Iterable[str] | None) -> bool:
    """Whether a turn on watch only asks if it goes on waiting."""
    return any(isinstance(note, WatchNote) and note.is_quiet for note in notes or ())


def as_news(notes: Iterable[str] | None) -> list[str]:
    """The same notes for a planner that has to decide on them as if they brought news."""
    return [WatchNote(note, note.advice) if isinstance(note, WatchNote) else note for note in notes or ()]
