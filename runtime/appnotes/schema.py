from __future__ import annotations

from dataclasses import dataclass

from ..lang import fold

MAX_APPS = 10
MAX_NOTES_PER_APP = 5
MAX_NOTE_CHARACTERS = 200


@dataclass(frozen=True)
class AppNote:
    bundle_id: str
    app_name: str
    text: str


def group(note: AppNote) -> str:
    """Which app a note belongs to: its bundle id when it has one, else its folded name."""
    return note.bundle_id or fold(note.app_name)


def belongs_to(note: AppNote, bundle_id: str, app_name: str) -> bool:
    """Whether the note is about the app with this bundle id and name.

    The bundle id is the exact identity; the folded app name is the fallback for an app that
    reports none, which is how the notes of a name-only entry still reach the app in front.
    """
    if bundle_id and note.bundle_id:
        return note.bundle_id == bundle_id
    return fold(note.app_name) == fold(app_name)
