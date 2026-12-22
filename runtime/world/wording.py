from __future__ import annotations

from functools import cache, lru_cache

from ..phrases import PhraseIndex
from .phrasing import Sentence, Word, Words, listed_in, phrases, spoken, template, values_in


def captured_alike(ask: str, transcript: str, lang: str) -> dict[str, str] | None:
    """What a sentence says in each hole of a request that it asks for in other words.

    Only the courtesy around a sentence and the phrases that its language lists as the same may differ. Any
    other word that is new, missing or somewhere else makes it another request.
    """
    return values_in(_asked(ask, lang), Sentence(transcript, lang, canonical(transcript, lang)))


@lru_cache(maxsize=1024)
def _asked(ask: str, lang: str) -> tuple[tuple[Words, ...], Words]:
    """The runs and the holes of a request, with the phrase that stands for each one it says."""
    (first, *others), names = template(ask)
    *others, last = [first[_courtesy_before(first, lang):], *others]
    runs = (*others, last[:len(last) - _courtesy_after(last, lang)])

    return tuple(tuple(phrase for phrase, _ in _phrases_in(run, lang)) for run in runs), names


@lru_cache(maxsize=16)
def canonical(transcript: str, lang: str) -> tuple[Word, ...]:
    """The phrases of a sentence without its courtesy, each folded to the one that stands for all that say the same."""
    words = spoken(transcript)
    folded = tuple(word.folded for word in words)
    words = words[_courtesy_before(folded, lang):len(words) - _courtesy_after(folded, lang)]

    said = []
    for phrase, taken in _phrases_in(tuple(word.folded for word in words), lang):
        start, end = words[taken][0].start, words[taken][-1].end
        said.append(Word(transcript[start:end], phrase, start, end))

    return tuple(said)


def _phrases_in(words: Words, lang: str) -> list[tuple[str, slice]]:
    same = _same(lang)
    known, found, place = _index(lang), [], 0
    while place < len(words):
        taken = slice(place, place + (known.width_at(words, place) or 1))
        found.append((same.get(words[taken], words[place]), taken))
        place = taken.stop

    return found


def _courtesy_before(words: Words, lang: str) -> int:
    courtesy, width = phrases(lang, "world", "courtesy"), 0
    while found := courtesy.width_at(words, width):
        width += found

    return width


def _courtesy_after(words: Words, lang: str) -> int:
    width = 0
    while found := next((len(phrase) for phrase in phrases(lang, "world", "courtesy")
                         if words[:len(words) - width][-len(phrase):] == phrase), 0):
        width += found

    return width


@cache
def _same(lang: str) -> dict[Words, str]:
    """Each phrase that says the same as others, and the first of them."""
    groups = [[tuple(word.folded for word in spoken(str(phrase))) for phrase in group]
              for group in listed_in(lang, "world", "same")]

    return {phrase: " ".join(group[0]) for group in groups for phrase in group}


@cache
def _index(lang: str) -> PhraseIndex:
    return PhraseIndex(sorted(_same(lang), key=len, reverse=True))
