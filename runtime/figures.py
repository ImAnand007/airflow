from __future__ import annotations

import re
from collections import Counter, deque

LEAD = "Figures that changed since then, each from the oldest to the latest:"
MOST_FIGURES = 6
MOST_VALUES = 5
MOST_CHARACTERS = 60

_DIGITS = re.compile(r"\d+")
_CLOCK = re.compile(r"\d{1,2}:\d{2}")

Name = tuple[str, str]


class Figures:
    def __init__(self) -> None:
        """Remember the values that each named figure of the screen took, also those between two turns."""
        self._values: dict[Name, deque[str]] = {}

    def see(self, texts: list[str]) -> None:
        """Take in the figures of one more read."""
        for name, shown in _named(texts).items():
            values = self._values.setdefault(name, deque(maxlen=MOST_VALUES))
            if values and values[-1] == shown:
                continue

            values.append(shown)
            self._values[name] = self._values.pop(name)          # the one that changed last goes last

    def forget(self) -> None:
        """Start from the next read."""
        self._values.clear()

    def note(self) -> str:
        """The figures that changed last, for the planner, or an empty text."""
        changed = [(name, values) for name, values in self._values.items() if len(values) > 1]
        if not changed:
            return ""

        lines = [f"{label}: {' -> '.join(values)}".removeprefix(": ") for (label, _), values in changed[-MOST_FIGURES:]]

        return "\n".join((LEAD, *lines))


def _named(texts: list[str]) -> dict[Name, str]:
    """Each text that holds a figure, by the words before it and its own; not an hour, nor one of two alike."""
    found: list[tuple[Name, str]] = []
    label = ""
    for text in texts:
        if not _DIGITS.search(text):
            label = text[:MOST_CHARACTERS]
        elif not _CLOCK.search(text):
            found.append(((label, _DIGITS.sub("", text)), text[:MOST_CHARACTERS]))

    times_shown = Counter(name for name, _ in found)

    return {name: shown for name, shown in found if times_shown[name] == 1}
