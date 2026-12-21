from __future__ import annotations

from dataclasses import replace

from ..lang import fold
from . import clean
from .schema import MAX_APPS, MAX_NOTES_PER_APP, MAX_NOTE_CHARACTERS, AppNote, belongs_to, group


class NotesFull(ValueError):
    pass


def add(notes: list[AppNote], note: AppNote) -> list[AppNote]:
    """The notes with `note` kept, cleaned and within the limits.

    An empty app or text is refused, a note said again becomes the last one, and an app already at the
    note limit or the file already at the app limit raises NotesFull.
    """
    candidate = _prepared(note)
    others = [item for item in notes if item != candidate]
    if _count_for_app(others, candidate) >= MAX_NOTES_PER_APP:
        raise NotesFull(f"an app holds at most {MAX_NOTES_PER_APP} notes")
    if _count_apps(others) >= MAX_APPS and not _has_app(others, candidate):
        raise NotesFull(f"there are at most {MAX_APPS} apps with notes")
    return [*others, candidate]


def remove(notes: list[AppNote], app: str) -> list[AppNote]:
    """The notes without those of `app`, named by bundle id or by app name."""
    return [note for note in notes if not _names_app(note, app)]


def last(notes: list[AppNote], front: AppNote) -> AppNote | None:
    """The note kept last for the app of `front`, or None when it has none."""
    return next((note for note in reversed(notes) if belongs_to(note, front.bundle_id, front.app_name)), None)


def bounded(notes: list[AppNote]) -> list[AppNote]:
    """The notes cut to the limits: five per app, ten apps, and at most 200 characters each."""
    kept: list[AppNote] = []
    for note in notes:
        capped = replace(note, text=note.text[:MAX_NOTE_CHARACTERS])
        if _count_for_app(kept, capped) >= MAX_NOTES_PER_APP:
            continue
        if _count_apps(kept) >= MAX_APPS and not _has_app(kept, capped):
            continue
        kept.append(capped)
    return kept


def _prepared(note: AppNote) -> AppNote:
    if not note.bundle_id.strip() and not note.app_name.strip():
        raise ValueError("a note needs an app")
    text = clean.note_line(note.text)
    if not text:
        raise ValueError("a note needs text")
    if len(text) > MAX_NOTE_CHARACTERS:
        raise ValueError(f"a note holds at most {MAX_NOTE_CHARACTERS} characters")
    return replace(note, text=text)


def _names_app(note: AppNote, app: str) -> bool:
    return note.bundle_id == app or fold(note.app_name) == fold(app)


def _count_for_app(notes: list[AppNote], note: AppNote) -> int:
    return sum(1 for item in notes if group(item) == group(note))


def _count_apps(notes: list[AppNote]) -> int:
    return len({group(note) for note in notes})


def _has_app(notes: list[AppNote], note: AppNote) -> bool:
    return any(group(item) == group(note) for item in notes)
