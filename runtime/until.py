from __future__ import annotations

from collections.abc import Sequence

from .lang import fold


def without_until(words: list[str], phrases: Sequence[tuple[str, ...]]) -> list[str] | None:
    """The words of a clause without the "until I tell you to stop" said at its end or its start.

    Args:
        words: The clause's words, as heard.
        phrases: The pack's until phrases, folded, longest first.

    Returns:
        The rest of the clause; None when no phrase was said there, or nothing else was.
    """
    folded = [fold(word) for word in words]
    for phrase in phrases:
        width = len(phrase)
        if width < len(folded) and tuple(folded[-width:]) == phrase:
            return words[:-width]
        if width < len(folded) and tuple(folded[:width]) == phrase:
            return words[width:]
    return None


def repeatable_line(lines: Sequence[str | None], allowed: Sequence[str]) -> str | None:
    """The one line a clause resolves to, when it may run again and again (data/fast.yaml:
    repeat.lines); None for a clause of no line, of different lines, or of a line that opens,
    types, presses an element, drags or sends."""
    distinct = set(lines)
    if len(distinct) != 1:
        return None

    line = distinct.pop()
    return line if line in allowed else None
