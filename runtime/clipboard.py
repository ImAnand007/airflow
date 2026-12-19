"""The system clipboard: text in and out, behind an injectable pasteboard.

    get()             -> the text that is on the clipboard now ("" when there is none)
    set("hola")       -> True when the text was written

AppKit is imported inside the functions, so this module imports anywhere and the engine stays
independent of the operating system; a test hands in a fake pasteboard instead.

Text only: an image or a file on the clipboard reads as "", because every action line that uses
it carries or produces text. Nothing here raises: a clipboard that cannot be read is an empty
one, and one that cannot be written says so, so the executor can report it as a failed action
instead of a crash.
"""
from __future__ import annotations

# The plain-text pasteboard type. It is written as its literal value, not read from AppKit, so
# asking for the text does not need the framework when a pasteboard was injected.
TEXT_TYPE = "public.utf8-plain-text"


def _pasteboard(pasteboard=None):
    """The injected pasteboard, or the system one (AppKit is imported here, not at the top)."""
    if pasteboard is not None:
        return pasteboard
    from AppKit import NSPasteboard
    return NSPasteboard.generalPasteboard()


def get(pasteboard=None) -> str:
    """The text on the clipboard, or "" when there is none or it cannot be read."""
    try:
        text = _pasteboard(pasteboard).stringForType_(TEXT_TYPE)
        return str(text or "")
    except Exception:  # noqa: BLE001  an unreadable clipboard is an empty one
        return ""


def set(text: str, pasteboard=None) -> bool:
    """Put `text` on the clipboard, replacing what was there. False when that failed."""
    try:
        board = _pasteboard(pasteboard)
        board.clearContents()
        return bool(board.setString_forType_(text, TEXT_TYPE))
    except Exception:  # noqa: BLE001  a clipboard that cannot be written says so
        return False
