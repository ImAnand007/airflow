"""The system clipboard: text in and out, behind an injectable pasteboard.

    get()             -> the text that is on the clipboard now ("" when there is none)
    set("hola")       -> True when the text was written
    summarize(text)   -> how many characters it holds and its first words
    change_count()    -> a token that changes when the clipboard changes, or None
    holds_more_than_text() -> True for a file or a picture

Without an explicit pasteboard the platform host owns the clipboard. Nothing here raises: an
unreadable clipboard is an empty one, and one that cannot be written says so.
"""
from __future__ import annotations

from typing import Any

# The plain-text pasteboard type. It is written as its literal value, not read from AppKit, so
# asking for the text does not need the framework when a pasteboard was injected.
TEXT_TYPE = "public.utf8-plain-text"
FILE_TYPE = "public.file-url"

NOTHING_SELECTED = ('nothing was selected; to take a part use copy "the text" or '
                    'select_text "the words" then copy, and copy_page takes the whole page')


def _read_pasteboard(pasteboard: Any) -> str:
    try:
        text = pasteboard.stringForType_(TEXT_TYPE)
        return str(text or "")
    except Exception:  # noqa: BLE001  an unreadable clipboard is an empty one
        return ""


def _write_pasteboard(pasteboard: Any, text: str) -> bool:
    try:
        pasteboard.clearContents()
        return bool(pasteboard.setString_forType_(text, TEXT_TYPE))
    except Exception:  # noqa: BLE001  a clipboard that cannot be written says so
        return False


def _coerce_change_count(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None

    return value


def _read_change_count(pasteboard: Any) -> int | None:
    try:
        value = pasteboard.changeCount()
    except Exception:  # noqa: BLE001  a pasteboard that cannot report its revision is unavailable
        return None

    return _coerce_change_count(value)


def _read_holds_more_than_text(pasteboard: Any) -> bool:
    try:
        types = list(pasteboard.types() or ())
    except Exception:  # noqa: BLE001  a pasteboard that cannot say what it holds holds nothing
        return False

    return bool(types) and (FILE_TYPE in types or TEXT_TYPE not in types)


def get(pasteboard: Any = None) -> str:
    """The text on the clipboard, or "" when there is none or it cannot be read."""
    if pasteboard is not None:
        return _read_pasteboard(pasteboard)

    try:
        from . import host
        return str(host.current().clipboard.get() or "")
    except Exception:  # noqa: BLE001  an unreadable clipboard is an empty one
        return ""


def set(text: str, pasteboard: Any = None) -> bool:
    """Put `text` on the clipboard, replacing what was there. False when that failed."""
    if pasteboard is not None:
        return _write_pasteboard(pasteboard, text)

    try:
        from . import host
        return bool(host.current().clipboard.set(text))
    except Exception:  # noqa: BLE001  a clipboard that cannot be written says so
        return False


def summarize(text: str, limit: int) -> str:
    """The clipboard's length and first words, as the planner reads them."""
    words = " ".join(text.split())
    if not words:
        return "the clipboard holds no text"

    excerpt = words if len(words) <= limit else words[:limit] + "..."

    return f'{len(text)} characters on the clipboard: "{excerpt}"'


def change_count(pasteboard: Any = None) -> int | None:
    """A token that changes when the clipboard contents change, or None when unreadable."""
    if pasteboard is not None:
        return _read_change_count(pasteboard)

    try:
        from . import host
        value = host.current().clipboard.change_count()
    except Exception:  # noqa: BLE001  a clipboard that cannot report its revision is unavailable
        return None

    return _coerce_change_count(value)


def holds_more_than_text(pasteboard: Any = None) -> bool:
    """Whether the clipboard holds a file, a picture or anything else that is not a plain text."""
    if pasteboard is not None:
        return _read_holds_more_than_text(pasteboard)

    try:
        from . import host
        return bool(host.current().clipboard.holds_more_than_text())
    except Exception:  # noqa: BLE001  a clipboard that cannot say what it holds holds nothing
        return False
