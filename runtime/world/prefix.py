from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from functools import cache
from itertools import chain

from .. import negation
from ..lang import document
from ..phrases import PhraseIndex
from ..quoted import find_spans, is_inside
from .phrasing import Word, Words, index_of, listed_in, phrases, spoken
from .wording import canonical


@dataclass(frozen=True)
class Prefix:
    text: str
    is_ended: bool = True                    # a value at its end does not go on after the joining word

    def holds(self, values: Iterable[str]) -> bool:
        """Whether these values are whole: "a folder named read and write tests" may be about one folder."""
        return self.is_ended or not any(self.text.endswith(value.split()[-1]) for value in values)


def prefixes(request: str, lang: str) -> Iterator[Prefix]:
    """The first parts of a request that a joining word parts from another instruction, the longest first.

    None ends in a quoted or a dictated text, or before words that say something about it, and a language that
    does not list those words has none.
    """
    if not phrases(lang, "world", "refers_back"):
        return

    words, quotations = spoken(request), find_spans(request)
    folded = tuple(word.folded for word in words)
    joins, dictation = phrases(lang, "fast", "conjunctions"), phrases(lang, "world", "dictation")
    for place in range(len(words) - 1, 0, -1):
        last, join, following = words[place - 1], words[place], words[place + joins.width_at(folded, place):]
        is_said = is_inside(quotations, join.start, join.end) or dictation.occurs_in(folded[:place])
        if is_said or not following or following[0] is join:
            continue

        text = request[:last.end]
        if _parts(text, request[following[0].start:], lang):
            yield Prefix(text, _is_over(last, request[last.end:join.start]) and not negation.dictates(text, lang))


def _is_over(last: Word, gap: str) -> bool:
    """Whether a value ends with this word: it is written as a name or a number, or a pause or a quote follows it."""
    return not last.text[0].islower() or bool(gap.strip())


def _parts(text: str, rest: str, lang: str) -> bool:
    """Whether the rest asks for something else by itself and leaves what came before as it is.

    With the same verb again, what ends the sentence may be about both: "make a list and make a note in Work".
    """
    first, second = _plain(text, lang), _plain(rest, lang)
    if not _verbs(lang).width_at(second, 0) or first[:1] == second[:1] or rest[0].isupper():
        return False

    return not negation.negates(rest, lang) and not _refers_back(second, lang)


def _refers_back(words: Words, lang: str) -> bool:
    """Whether words point at something said or shown before, by themselves or at the end of a verb ("guardala").

    What is dictated after them does not count.
    """
    verbs, dictation = _verbs(lang), phrases(lang, "world", "dictation")
    own = words[:next((place for place in range(len(words)) if dictation.width_at(words, place)), len(words))]
    stems = (word.removesuffix(str(ending)) for ending in listed_in(lang, "world", "pronoun_endings")
             for word in own if word.endswith(str(ending)))

    return phrases(lang, "world", "refers_back").occurs_in(own) or any((stem,) in verbs for stem in stems)


def _plain(text: str, lang: str) -> Words:
    """The words of a text without its courtesy, the same ones for all the phrases that say the same."""
    return tuple(" ".join(phrase.folded for phrase in canonical(text, lang)).split())


@cache
def _verbs(lang: str) -> PhraseIndex:
    """The verbs a language starts an instruction with."""
    return index_of(map(str, chain.from_iterable(document(lang)["fast"]["verbs"].values())))
