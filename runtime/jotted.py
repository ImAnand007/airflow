from __future__ import annotations

from . import lang as L
from .pack import _Pack
from .playback import TOKEN, starts


def is_jotted(pack: _Pack, text: str) -> bool:
    """Whether a request says to note something down without saying where."""
    tokens = [L.fold(token.group(0)) for token in TOKEN.finditer(text)]
    start = 0
    while start < len(tokens) and (width := starts(tokens, start, pack.fillers)):
        start += width

    return bool(pack.jot_words.width_at(tokens, start))
