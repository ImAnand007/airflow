from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from ..revision import is_same_window
from .enums import Ending, Mode
from .limits import MOST_READS_TO_SETTLE, READS_THAT_CONFIRM, SECONDS_BETWEEN_READS, SECONDS_GONE, STEP_IN_SECONDS
from .said import Said, are_new

if TYPE_CHECKING:
    from ..moving.pace import Pace
    from ..snapshot import Snapshot
    from .words import AwaitedWords

READ_ERRORS = (AttributeError, LookupError, OSError, RuntimeError, TypeError, ValueError)


@dataclass(frozen=True)
class Outcome:
    ending: Ending
    texts: tuple[str, ...] = ()              # what came, or what was there already
    snapshot: Snapshot | None = None         # the read that showed it


@dataclass
class WordTrap:
    words: AwaitedWords
    mode: Mode
    pace: Pace
    read: Callable[[], Snapshot]
    _before: Snapshot = field(init=False)
    _said_before: Said = field(init=False)
    _had_words: list[str] = field(init=False)
    _confirmed: int = field(default=0, init=False)              # reads in a row without the words that have to go
    _news: list[str] = field(default_factory=list, init=False)
    _gone_since: float | None = field(default=None, init=False)

    def begin(self, before: Snapshot, *, is_known: bool, has_acted: bool) -> Outcome | None:
        """Take in the screen the wait was planned on; an outcome when there is nothing to wait for.

        Args:
            before: That read of the window.
            is_known: Whether the planner was told that the words are there, so that only a new text counts.
            has_acted: Whether what a line of the same reply did may still be arriving: it is no news.
        """
        before = self._settled(before) if has_acted else before
        self._before, self._said_before = before, Said.by(before)
        self._had_words = self._said_before.with_words(self.words, self.mode)
        is_already = not self._had_words if self.mode is Mode.GONE else bool(self._had_words)
        if not self.words or is_already and not is_known:
            return Outcome(Ending.ALREADY, tuple(self._had_words))

        return None

    def spring(self, longest_in_seconds: float) -> Outcome:
        """Read the window again and again until the words come, something else does or the time is up."""
        clock = self.pace.clock
        began = clock()
        while not self.pace.stopped():
            read_at = clock()
            outcome = self._look()
            if outcome is not None:
                return outcome
            if clock() - began >= longest_in_seconds:
                return Outcome(Ending.NEVER)

            self._rest(read_at, clock() - read_at)

        return Outcome(Ending.STOPPED)

    def _settled(self, before: Snapshot) -> Snapshot:
        """The first read that says the same as the one before it."""
        for _ in range(MOST_READS_TO_SETTLE):
            earlier = before
            self._rest(self.pace.clock(), 0.0)
            before = self._read_once() or earlier
            if Said.by(before) == Said.by(earlier):
                break

        return before

    def _rest(self, read_at: float, spent: float) -> None:
        """Let the app work: at most half of the time goes to reading it, however slow it answers."""
        until = read_at + max(SECONDS_BETWEEN_READS, 2 * spent)
        remaining = until - self.pace.clock()
        while remaining > 0 and not self.pace.stopped():
            step = min(STEP_IN_SECONDS, remaining)
            self.pace.reader.pump(step)
            remaining = min(remaining - step, until - self.pace.clock())

    def _look(self) -> Outcome | None:
        now = self._read_once()
        if now is None:
            return None
        if not is_same_window(self._before, now):
            return Outcome(Ending.LOST)

        said = Said.by(now)
        came = self._came(said)
        if came is not None:
            return Outcome(Ending.CAME, tuple(came), now)

        return self._other_news(said)

    def _read_once(self) -> Snapshot | None:
        try:
            now = self.read()
        except READ_ERRORS:
            return None

        return None if (now.stats.get("window") or {}).get("error") else now

    def _came(self, said: Said) -> list[str] | None:
        """The texts that end the wait, None while it goes on."""
        with_words = said.with_words(self.words, self.mode)
        if self.mode is not Mode.GONE:
            return are_new(with_words, self._had_words, self.words) or None

        self._confirmed = 0 if with_words else self._confirmed + 1

        return self._had_words if self._confirmed >= READS_THAT_CONFIRM else None

    def _other_news(self, said: Said) -> Outcome | None:
        """What the planner has to judge: a text that came, on the read after it, or one that stays away."""
        if self._news:
            return Outcome(Ending.NEWS, tuple(self._news))

        self._news = said.came_since(self._said_before)
        went = [] if self._confirmed else said.went_since(self._said_before)
        if not went:
            self._gone_since = None
            return None
        if self._gone_since is None:
            self._gone_since = self.pace.clock()

        return Outcome(Ending.NEWS) if self.pace.clock() - self._gone_since >= SECONDS_GONE else None
