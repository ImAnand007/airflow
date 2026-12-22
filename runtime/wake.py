from __future__ import annotations

from . import lang as L


class Wake:
    """The wake phrase at the start of a sentence, and the command that follows it.

    The comparison is folded (`runtime/lang.fold`) so the recogniser's spelling and accents do
    not matter, but the command comes back with its original spelling, ready for the rules. A
    phrase has to end at a word boundary ("che" is not the wake in "chequeá"). Every language's
    phrases are tried whatever language was detected: on three words the detected language is
    often wrong, and the phrase is what tells us the sentence is for the agent at all.
    """

    def __init__(self, phrases: dict[str, list[str]] | None = None):
        source = _pack_wake() if phrases is None else phrases
        self._phrases = {str(k): [str(p) for p in v]
                         for k, v in (source or {}).items() if isinstance(v, list) and v}

    def strip(self, text: str, lang: str) -> str | None:
        """The command after the wake phrase, "" when only the phrase was heard, else None."""
        return _after_phrase(text, self._every_phrase())

    def without_address(self, text: str) -> str:
        """The request after a wake phrase of several words, else the text: one word alone may be its subject."""
        return _after_phrase(text, [phrase for phrase in self._every_phrase() if len(_phrase_words(phrase)) > 1]) or text

    def _every_phrase(self) -> list[str]:
        out: list[str] = []
        for phrases in self._phrases.values():
            out.extend(p for p in phrases if p not in out)
        return out


def _after_phrase(text: str, phrases: list[str]) -> str | None:
    folded, where = _fold_with_map(text)
    start = next((i for i, c in enumerate(folded) if c.isalnum()), None)
    if start is None:
        return None

    ordered = sorted(phrases, key=lambda p: len(L.fold(str(p)).strip()), reverse=True)
    for phrase in ordered:
        end = _match_phrase(folded, start, _phrase_words(phrase))
        if end is None:
            continue

        rest = text[where[end - 1] + 1:]
        cut = next((i for i, c in enumerate(rest) if c.isalnum()), len(rest))
        return rest[cut:]

    return None


def _match_phrase(folded: str, start: int, words: list[str]) -> int | None:
    """End index in `folded` when the phrase's words match from `start`, else None."""
    if not words:
        return None

    position = start
    for word_index, word in enumerate(words):
        if word_index > 0:
            position = _skip_separators(folded, position)
        if position is None or not _word_starts_at(folded, position, word):
            return None
        position += len(word)

    return position


def _word_starts_at(folded: str, position: int, word: str) -> bool:
    end = position + len(word)
    if not folded.startswith(word, position):
        return False
    return end == len(folded) or not folded[end].isalnum()


def _skip_separators(folded: str, position: int) -> int | None:
    start = position
    while position < len(folded) and _is_phrase_separator(folded[position]):
        position += 1
    if position == start:
        return None
    return position


def _phrase_words(phrase: str) -> list[str]:
    words: list[str] = []
    current: list[str] = []
    for character in L.fold(str(phrase)):
        if not _is_phrase_separator(character):
            current.append(character)
            continue
        if current:
            words.append("".join(current))
            current = []
    if current:
        words.append("".join(current))
    return words


def _is_phrase_separator(character: str) -> bool:
    return character == "," or character.isspace()


def _fold_with_map(text: str) -> tuple[str, list[int]]:
    """The folded text and, for every folded character, the index it came from in `text`.

    Folding can change the number of characters ("á" -> "a"), so the map is what lets `strip`
    cut the original string after a phrase matched on the folded one.
    """
    chars: list[str] = []
    where: list[int] = []
    for i, ch in enumerate(text):
        for c in L.fold(ch):
            chars.append(c)
            where.append(i)
    return "".join(chars), where


def _pack_wake() -> dict[str, list[str]]:
    """Every pack's `wake` list. Read raw, because `LangPack` keeps only the fields it knows."""
    out: dict[str, list[str]] = {}
    for code in L.available():
        phrases = L.document(code).get("wake")
        if isinstance(phrases, list) and phrases:
            out[code] = [str(p) for p in phrases]
    return out
