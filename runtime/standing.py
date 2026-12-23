from __future__ import annotations

from collections.abc import Iterable


class StandingNote(str):
    """A note that stays the same from turn to turn of a task, so a cloud model may read it from its cache."""


def standing_notes(notes: Iterable[str] | None) -> list[str]:
    """The notes that stay the same in every turn."""
    return [note for note in notes or () if isinstance(note, StandingNote)]


def turn_notes(notes: Iterable[str] | None) -> list[str]:
    """The notes that belong to this turn."""
    return [note for note in notes or () if not isinstance(note, StandingNote)]
