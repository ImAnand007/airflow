from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from math import inf

from .figures import Figures
from .snapshot import Snapshot
from .surface import SURFACE_KIND

MOST_SIGHTINGS = 12
MOST_CHARACTERS = 160
MOMENT_SECONDS = 10.0
APPEARED = "appeared"
WENT = "went"
LEAD = "On watch for {seconds} s."
CHANGES_LEAD = "Texts that appeared or went on the screen since then, with the second they did:"
NO_CHANGES = "No text appeared or went on the screen since then."
NOT_NEWS = frozenset(("menu", "row", SURFACE_KIND))

_NOT_LETTERS = re.compile(r"[\W\d_]+")
_CLOCK = re.compile(r"\b\d{1,2}:\d{2}(?::\d{2})?\b")


@dataclass(frozen=True)
class Sighting:
    second: int
    change: str
    text: str


class Sightings:
    def __init__(self, clock: Callable[[], float]) -> None:
        """Remember which texts came and went, so that one that is gone by the planner's next turn is still told."""
        self._clock, self._news_count, self._flicker_count = clock, 0, 0
        self._began_at_s = self._news_at_s = 0.0
        self._reads: dict[str, tuple[frozenset[str], frozenset[str]]] = {}
        self._kept: list[Sighting] = []
        self._went_at_s: dict[str, float] = {}
        self._flickering: set[str] = set()        # what was gone for only a moment once: a read that misses some texts
        self._figures = Figures()

    def begin(self) -> None:
        """Count the seconds from now."""
        self._began_at_s = self._news_at_s = self._clock()

    def see(self, reader: str, snapshot: Snapshot) -> None:
        """Compare a read with the one before it by the same reader: two readers may not list the same texts."""
        self._figures.see(snapshot.texts)
        shown = (frozenset(snapshot.texts), _labels(snapshot))
        before = self._reads.get(reader)
        self._reads[reader] = shown
        if before is None:
            return

        for earlier, later in zip(before, shown, strict=True):
            if came_and_went := changes(earlier, later):
                self._keep(came_and_went)
                return

    def forget_screen(self) -> None:
        """Start from the next read: what an action of the task changed is not told as something that came by itself.

        What came while the action ran cannot be told from it, so the next turn is one with news.
        """
        self._news_at_s = self._clock()
        self._news_count += 1
        self._reads.clear()
        self._figures.forget()

    def quiet_seconds(self) -> float:
        """How long ago a text last appeared, or the task last acted."""
        return self._clock() - self._news_at_s

    @property
    def news_count(self) -> int:
        """How many times words came or went, and not only figures, the picture or a text that flickers."""
        return self._news_count

    @property
    def flicker_count(self) -> int:
        """How many times a text came or went that was gone for only a moment before."""
        return self._flicker_count

    def note(self) -> str:
        """What came and went, for the planner."""
        lead = LEAD.format(seconds=self._seconds())
        lines = [f'{sighting.second} s {sighting.change}: "{sighting.text}"' for sighting in self._kept]
        came_and_went = "\n".join((f"{lead} {CHANGES_LEAD}", *lines)) if lines else f"{lead} {NO_CHANGES}"

        return "\n".join(filter(None, (came_and_went, self._figures.note())))

    def _keep(self, came_and_went: Iterable[tuple[str, str]]) -> None:
        for change, text in came_and_went:
            self._keep_one(change, text[:MOST_CHARACTERS])

    def _keep_one(self, change: str, text: str) -> None:
        name = _name(text)
        latest = next((sighting for sighting in reversed(self._kept) if _name(sighting.text) == name), None)
        if change == APPEARED and self._clock() - self._went_at_s.get(name, -inf) <= MOMENT_SECONDS:
            self._flickering.add(name)
            if latest is not None and latest.change == WENT:
                self._kept.remove(latest)        # it is back as it was: a page draws again, or a read missed it
            return
        if latest is not None and latest.change == change:
            return

        self._count(change, name)
        self._kept.append(Sighting(self._seconds(), change, text))
        if len(self._kept) > MOST_SIGHTINGS:
            del self._kept[_least_telling(self._kept)]

    def _count(self, change: str, name: str) -> None:
        if change == WENT:
            self._went_at_s[name] = self._clock()
        if name in self._flickering:
            self._flicker_count += 1
            return

        self._news_count += 1
        if change == APPEARED:
            self._news_at_s = self._clock()

    def _seconds(self) -> int:
        return int(self._clock() - self._began_at_s)


def _labels(snapshot: Snapshot) -> frozenset[str]:
    return frozenset(element.label for element in snapshot.elements
                     if not element.offscreen and not element.secure and element.kind not in NOT_NEWS)


def changes(before: frozenset[str], after: frozenset[str]) -> list[tuple[str, str]]:
    """The texts of only one of two reads, without those where only a figure is another."""
    worded_before, worded_after = _wordings(before), _wordings(after)
    came = sorted(text for text in after - before if wording(text) not in worded_before)
    went = sorted(text for text in before - after if wording(text) not in worded_after)

    return [(APPEARED, text) for text in came] + [(WENT, text) for text in went]


def _name(text: str) -> str:
    """What tells a text from others, whatever hour a clock in it shows."""
    return _CLOCK.sub("", text)


def _least_telling(kept: list[Sighting]) -> int:
    """The first change that a later one tells again with another figure, then the first text that went, or the oldest."""
    told = [(sighting.change, wording(sighting.text)) for sighting in kept]
    has_figure = [any(map(str.isdigit, sighting.text)) for sighting in kept]
    is_told_again = (index for index, change in enumerate(told) if has_figure[index] and change in told[index + 1:])

    return next(is_told_again, next((index for index, sighting in enumerate(kept) if sighting.change == WENT), 0))


def _wordings(texts: frozenset[str]) -> frozenset[str]:
    return frozenset(("", *map(wording, texts)))


def wording(text: str) -> str:
    """A text without its figures, which may change all the time."""
    return _NOT_LETTERS.sub(" ", text).strip()
