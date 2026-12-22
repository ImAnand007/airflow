from __future__ import annotations

from collections.abc import Sequence

from .pack import _Pack, _content

Phrases = Sequence[tuple[tuple[str, ...], str]]


def scroll(pack: _Pack, tokens: list[str]) -> tuple[str | None, bool]:
    """(direction, could still get longer) for these words: ("down", True) is "bajá", which
    a "bajá un poco" may still complete; (None, False) is not a scroll phrase at all."""
    words = _content(tokens, pack.fillers, pack.articles)
    if not words:
        return None, False

    direction, longer = _named(words, pack.scroll)
    if direction is not None:
        return direction, longer

    grammar_direction, grammar_longer = pack.scroll_grammar.match(words)

    return grammar_direction, longer or grammar_longer


def window(pack: _Pack, tokens: list[str]) -> tuple[str | None, bool]:
    """(side, could still get longer) for these words: (None, True) is the beginning of a
    phrase ("ventana"), which a "ventana a la izquierda" may still complete."""
    return _named(_content(tokens, pack.fillers, pack.articles), pack.window)


def player(pack: _Pack, tokens: list[str]) -> tuple[str | None, bool]:
    """(control, could still get longer) for these words, the way a scroll phrase is read."""
    return _named(_content(tokens, pack.fillers, pack.articles), pack.player)


def starts_scroll(pack: _Pack, tokens: list[str]) -> bool:
    """Whether a scroll phrase begins with the first of these words."""
    words = _content(tokens, pack.fillers, pack.articles)
    if not words:
        return False

    return _starts(words, pack.scroll) or pack.scroll_grammar.match(words).direction is not None


def starts_window(pack: _Pack, tokens: list[str]) -> bool:
    """Whether a window phrase begins with the first of these words."""
    return _starts(_content(tokens, pack.fillers, pack.articles), pack.window)


def starts_player(pack: _Pack, tokens: list[str]) -> bool:
    """Whether a player-control phrase begins with the first of these words."""
    return _starts(_content(tokens, pack.fillers, pack.articles), pack.player)


def _named(words: tuple[str, ...], phrases: Phrases) -> tuple[str | None, bool]:
    if not words:
        return None, False

    named = next((name for phrase, name in phrases if phrase == words), None)
    longer = any(len(phrase) > len(words) and phrase[:len(words)] == words for phrase, _ in phrases)

    return named, longer


def _starts(words: tuple[str, ...], phrases: Phrases) -> bool:
    return bool(words) and any(words[:len(phrase)] == phrase for phrase, _ in phrases)
