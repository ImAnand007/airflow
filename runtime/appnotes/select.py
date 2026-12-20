from __future__ import annotations

import os

from ..snapshot import Snapshot
from . import clean
from .schema import AppNote, belongs_to

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PROMPT_FILE = os.path.join(ROOT, "data", "prompts", "appnotes.txt")
_PROMPT: str | None = None


def prompt() -> str:
    """The fixed line that tells the planner what these notes are and what they are not."""
    global _PROMPT
    if _PROMPT is None:
        with open(PROMPT_FILE, encoding="utf-8") as file:
            _PROMPT = " ".join(file.read().split())
    return _PROMPT


def for_app(notes: list[AppNote], snapshot: Snapshot) -> list[str]:
    """The notes of the app in front, as prompt lines, or [] when it has none.

    The bundle id in the read is matched first, the folded app name after it, and every line is
    cleaned here so what the planner reads can only be the user's own words.
    """
    bundle_id, app_name = _front(snapshot)
    lines = [clean.note_line(note.text) for note in notes if belongs_to(note, bundle_id, app_name)]
    lines = [line for line in lines if line]
    if not lines:
        return []
    return [prompt(), *lines]


def _front(snapshot: Snapshot) -> tuple[str, str]:
    app = snapshot.app or {}
    return str(app.get("bundle_id") or ""), str(app.get("name") or "")
