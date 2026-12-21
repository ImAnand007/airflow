from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from itertools import accumulate

from .. import negation
from ..world.phrasing import phrases, spoken

OTHER = "w"
# The letter each kind of word is read as, the first kind that fits, and the list of data/lang that holds it.
KINDS = (("s", "rules", "from_now"), ("a", "rules", "always"), ("v", "rules", "never"), ("n", "rules", "dont"),
         ("o", "rules", "dont_or_no"), ("t", "rules", "once"), ("k", "rules", "corrections"), ("p", "rules", "places"),
         ("f", "fast", "fillers"), ("x", "rules", "forbidding"), ("d", "rules", "asking"), ("i", "rules", "verbs"),
         ("c", "rules", "clitics"))
VERBS = "di"
_OPENING = r"(?:[ps][fko]*)*"
_FORBIDDEN = r"(?:nc*[xi]|oc*x)"             # "don't use", "no uses"
_RULE = re.compile(rf"""[fkot]*?(?P<rule>(?:
    {_OPENING}[as][fkps]*[di]                # always save, from now on save
    | {_OPENING}v[fp]*c*[xi]                 # never use
    | {_OPENING}s[fp]*{_FORBIDDEN}           # from now on don't use
    | (?:[ps]f*)*{_FORBIDDEN}(?=.+[sv]f*$)   # "no uses eso nunca más", "don't use that from now on"
    | (?P<verb_first>(?:[ps]f*)*{_FORBIDDEN}v  # "no uses nunca"
        | (?:(?:[ps][fko]*)+|(?<=[ko])f*)[di]a)  # "acá usá siempre", but not "play always on my mind"
    )(?P<object>[^t]+))""", re.VERBOSE)
_CLOSING = " \t\n.,;:!"
_SENTENCE_END = re.compile(r"[.;!]\s")


@dataclass(frozen=True)
class Rule:
    text: str
    is_risky: bool                           # it names something the safety gate asks about, beyond what it forbids


def rule(text: str, lang: str) -> Rule | None:
    """The standing preference a whole sentence states, in the user's own words, or None for any other sentence."""
    words = spoken(text)
    folded = tuple(word.folded for word in words)
    kinds, starts = _read(folded, lang)
    found = _RULE.fullmatch(kinds) if "?" not in text else None
    if found is None:
        return None
    if found["verb_first"] and phrases(lang, "rules", "titled").width_at(folded, starts[found.end("verb_first") - 2]):
        return None                          # "no, play always on my mind": the adverb begins a title or an option

    first, beyond = (words[starts[found.start(part)]].start for part in ("rule", "object"))
    if _SENTENCE_END.search(text[beyond:].strip(_CLOSING)):
        return None                          # what follows the preference is something else to do

    return Rule(text[first:].strip(_CLOSING), _names_risk(folded[starts[found.start("object")]:], lang))


def forgets(text: str, lang: str) -> bool:
    """Whether the whole sentence, fillers aside, asks to drop the last rule."""
    return _says(text, lang, "forget") or removes(text, lang)


def removes(text: str, lang: str) -> bool:
    """Whether it asks so in words that also fit a rule on the screen, like one of a mail filter."""
    return _says(text, lang, "remove")


def _says(text: str, lang: str, listed: str) -> bool:
    kinds, starts = _read(words := tuple(word.folded for word in spoken(text)), lang)
    start, end = len(kinds) - len(kinds.lstrip("ft")), len(kinds.rstrip("ft"))

    return words[starts[start]:starts[end]] in phrases(lang, "rules", listed)


def _names_risk(words: tuple[str, ...], lang: str) -> bool:
    return negation.names_risk(" ".join((*words, *(stem for word in words for stem in _stems(word, lang)))), lang)


def _read(words: tuple[str, ...], lang: str) -> tuple[str, list[int]]:
    """One letter for each phrase of the sentence, and the word each one starts at."""
    kinds, widths, place = "", [], 0
    while place < len(words):
        kind, width = _kind(words, place, lang)
        kinds, place = kinds + kind, place + width
        widths.append(width)

    return kinds, list(accumulate(widths, initial=0))


def _kind(words: tuple[str, ...], place: int, lang: str) -> tuple[str, int]:
    for kind, block, listed in KINDS:
        if width := phrases(lang, block, listed).width_at(words, place):
            return kind, width

    return _verb_with_clitic(words[place], lang), 1


def _verb_with_clitic(word: str, lang: str) -> str:
    """The kind of the verb in a word that carries its object: "guardalo" is read as "guardá"."""
    kinds = (_kind((stem,), 0, lang)[0] for stem in _stems(word, lang) if stem)

    return next((kind for kind in kinds if kind in VERBS), OTHER)


def _stems(word: str, lang: str) -> Iterator[str]:
    return (word.removesuffix(clitic) for (clitic,) in phrases(lang, "rules", "clitics") if word.endswith(clitic))
