from __future__ import annotations

from collections.abc import Iterable, Sequence

from .limits import CUT, SEPARATOR


def not_said(texts: Sequence[str], items: Iterable[str]) -> list[str]:
    """The texts of a window that no listed control already says whole, as words of its item."""
    said = {text for item in items for text in item.split(SEPARATOR) if not text.endswith(CUT)}

    return [text for text in texts if text not in said]
