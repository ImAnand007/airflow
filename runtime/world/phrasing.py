from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from functools import cache, lru_cache
from itertools import pairwise

from ..lang import available, document, fold
from ..phrases import PhraseIndex
from ..quoted import find_spans, is_inside
from .fields import PLACEHOLDER

NUMBER = "number"                   # a hole with this name takes nothing but a number, and one with the next, a file
FILE = "file"
PLAIN = "name"
# One more instruction at the end of a sentence ("... in Documents") adds at least two words to the value.
MAX_VALUE_WORDS = 2
MAX_DICTATED_WORDS = 12              # of a text after "that says"
EMPTY_WORDS = ("articles", "conjunctions", "determiners", "fillers", "months", "reference_joins", "repeat_words",
               "search_connectors", "search_references", "secret_nonvalues", "secret_value_breaks", "weekdays")

_EDGE = r"""\s.,;:!?¡¿…"'“”‘’«»()\[\]"""
_WORD = re.compile(rf"[^{_EDGE}](?:\S*[^{_EDGE}])?")
# An address, a path or a file name does something else than a plain word where the word was learned.
_SHAPED = re.compile(r"[./:@\\]")
_NUMERAL = re.compile(r"\d+(?:[.,:]\d+)*")
_FILE_NAME = re.compile(r"[^/:@\\]*\w\.(?=[a-z0-9]*[a-z])[a-z0-9]{2,5}", re.IGNORECASE)
_SHAPED_HOLE = re.compile(rf"({NUMBER}|{FILE})(?:_\d+)?")

type Words = tuple[str, ...]


@dataclass(frozen=True)
class Word:
    text: str
    folded: str
    start: int
    end: int


@dataclass(frozen=True)
class Sentence:
    text: str
    lang: str
    words: tuple[Word, ...]


@lru_cache(maxsize=16)
def spoken(text: str) -> tuple[Word, ...]:
    """The words of a sentence without the punctuation around them, as written and folded."""
    return tuple(Word(found[0], fold(found[0]), *found.span()) for found in _WORD.finditer(text))


@lru_cache(maxsize=1024)
def template(ask: str) -> tuple[tuple[Words, ...], Words]:
    """The folded words around the holes of a request, one run more than holes, and the names of the holes."""
    runs: list[Words] = [()]
    names: list[str] = []
    for word in _WORD.findall(ask):
        hole = PLACEHOLDER.fullmatch(word)
        if hole is None:
            runs[-1] += (fold(word),)
        else:
            names.append(hole[1])
            runs.append(())

    return tuple(runs), tuple(names)


def shape_of(text: str) -> str | None:
    """`number` or `file` for a value written as one, "" for plain words, None for an address or a path."""
    if _NUMERAL.fullmatch(text):
        return NUMBER
    if _FILE_NAME.fullmatch(text):
        return FILE

    return None if _SHAPED.search(text) else ""


def hole_for(value: str, name: str) -> str:
    """The name of the hole a value leaves: its shape, else the given name unless that one takes only a shape."""
    return shape_of(value) or (PLAIN if _SHAPED_HOLE.fullmatch(name) else name)


def example_of(ask: str) -> str:
    """A sentence that asks for this, with a value that any other hole in its place would take too."""
    def value(hole: re.Match[str]) -> str:
        shaped = _SHAPED_HOLE.fullmatch(hole[1])
        return "a.txt" if shaped and shaped[1] == FILE else "1"

    return PLACEHOLDER.sub(value, ask)


def naming_words(words: Words, lang: str) -> Words:
    """The words that name something: articles, joining words, references and fillers are left out."""
    empty, kept, place = _empty_words(lang), [], 0
    while place < len(words):
        width = empty.width_at(words, place)
        kept.extend(() if width else (words[place],))
        place += width or 1

    return tuple(kept)


@cache
def phrases(lang: str, block: str, name: str) -> PhraseIndex:
    """The phrases of one list of a language, none when the language or the list does not exist."""
    return index_of(map(str, listed_in(lang, block, name)))


def listed_in(lang: str, block: str, name: str) -> Sequence[object]:
    """What a block of a language lists under a name, nothing when either does not exist."""
    pack = document(lang) if lang in available() else {}

    return (pack.get(block) or {}).get(name) or ()


def captured(ask: str, transcript: str, lang: str) -> dict[str, str] | None:
    """What the sentence says in each hole of a request, or None when it may be asking for anything else.

    Case, accents and the punctuation around words do not count. The values keep the user's spelling.
    """
    return values_in(template(ask), Sentence(transcript, lang, spoken(transcript)))


def values_in(request: tuple[tuple[Words, ...], Words], sentence: Sentence) -> dict[str, str] | None:
    """What a sentence says in each hole between these runs of words, or None when it does not say them all."""
    runs, names = request
    holes = _holes(runs, tuple(word.folded for word in sentence.words))
    if holes is None or "{" in sentence.text or len(set(names)) < len(names):
        return None

    values = {name: _value(sentence, hole) for name, hole in zip(names, holes, strict=True)}
    dictation = phrases(sentence.lang, "world", "dictation")
    for name, hole, before in zip(names, holes, runs, strict=False):
        if not values[name] and _ends_in(before, dictation):
            values[name] = _dictated(sentence, hole)
    if not all(value and _fits(name, value) for name, value in values.items()):
        return None

    is_described = any(_describes(sentence, hole, before) for hole, before in zip(holes, runs, strict=False))
    return None if is_described else values


def places(run: Sequence[str], words: Sequence[str]) -> list[int]:
    """Where these words are, one after the other."""
    return [place for place in range(len(words) - len(run) + 1) if words[place:place + len(run)] == run]


def _holes(runs: tuple[Words, ...], said: Words) -> list[slice] | None:
    first, *middle, last = runs if len(runs) > 1 else (*runs, ())
    end = len(said) - len(last)
    if said[:len(first)] != first or said[max(end, 0):] != last:
        return None
    if len(runs) == 1:
        return [] if said == first else None

    starts, ends = [len(first)], []
    for run in middle:
        found = places(run, said[len(first):end])
        if len(found) != 1:
            return None
        ends.append(len(first) + found[0])
        starts.append(ends[-1] + len(run))

    return [slice(start, stop) for start, stop in zip(starts, [*ends, end], strict=True)]


def _fits(hole: str, value: str) -> bool:
    shaped, shape = _SHAPED_HOLE.fullmatch(hole), shape_of(value)

    return shape == shaped[1] if shaped else shape in ("", NUMBER)


def _value(sentence: Sentence, hole: slice) -> str:
    words, transcript = sentence.words[hole], sentence.text
    folded = tuple(word.folded for word in words)
    is_short = 0 < len(words) <= MAX_VALUE_WORDS and not _has_pause(words, transcript)
    if not is_short or naming_words(folded, sentence.lang) != folded:
        return ""

    text = " ".join(word.text for word in words)
    # "Tax Reports" is one name; in "taxes twice" the second word may say how to do it.
    is_name = not any(word.text[0].islower() for word in words[1:])
    is_hidden = transcript[:words[0].start].endswith(".")

    return text if is_name and not is_hidden else ""


def _describes(sentence: Sentence, hole: slice, before: Words) -> bool:
    """Whether words stand where a value does and only say what it is, as "after Lima" and "uppercase" do.

    Quoted, written with a capital letter, dictated or called a word ("the word all"), they are the value.
    """
    words, lang = sentence.words[hole], sentence.lang
    is_whole = _ends_in(before, phrases(lang, "world", "dictation"))
    is_called_a_word = len(words) == 1 and _ends_in(before, phrases(lang, "world", "word_nouns"))
    if is_whole or is_called_a_word or words[0].text[0].isupper():
        return False
    if is_inside(find_spans(sentence.text), words[0].start, words[-1].end):
        return False

    return bool(phrases(lang, "world", "describes").width_at(tuple(word.folded for word in words), 0))


def _dictated(sentence: Sentence, hole: slice) -> str:
    """A whole text, unless a pause, a joining word or a courtesy in it may be where the next instruction starts."""
    words, lang = sentence.words[hole], sentence.lang
    if not 0 < len(words) <= MAX_DICTATED_WORDS:
        return ""

    text = sentence.text[words[0].start:words[-1].end]
    folded = tuple(fold(text).split())
    goes_on = any(phrases(lang, *listed).occurs_in(folded) for listed in (("fast", "conjunctions"), ("world", "courtesy")))

    return "" if goes_on or len(folded) != len(spoken(text)) or _has_pause(words, sentence.text) else text


def _has_pause(words: tuple[Word, ...], transcript: str) -> bool:
    return any(transcript[left.end:right.start].strip() for left, right in pairwise(words))


def _ends_in(run: Words, listed: PhraseIndex) -> bool:
    said = tuple(" ".join(run).split())

    return any(said[-len(phrase):] == phrase for phrase in listed)


@cache
def _empty_words(lang: str) -> PhraseIndex:
    fast = document(lang)["fast"]
    listed = [*(phrase for name in EMPTY_WORDS for phrase in fast.get(name) or ()),
              *(fast.get("deixis") or {}).get("words", ())]

    return index_of(map(str, listed))


def index_of(listed: Iterable[str]) -> PhraseIndex:
    """These phrases with their words folded as those of a sentence, the longest first."""
    found = {tuple(word.folded for word in spoken(phrase)) for phrase in listed}

    return PhraseIndex(sorted(found - {()}, key=len, reverse=True))
