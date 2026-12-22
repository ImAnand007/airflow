from __future__ import annotations

import os
import re
from dataclasses import dataclass
from functools import lru_cache

import yaml

from . import lang as L

_DATA = os.path.join(L.ROOT, "data", "proper.yaml")
_TOKEN = re.compile(r"\w+(?:['’]\w+)*")
_PLACEHOLDER = re.compile(r"\{[^}]*\}")
_PAUSE = re.compile(r"[.,;!?]")
_OPENERS = ("dictation", "recipient", "password", "trust")
_SWAP_MIN_LETTERS = 5
_Found = dict[tuple[int, int], list[str]]
_Kept = dict[tuple[int, int], str]


@dataclass(frozen=True)
class ProperLimits:
    enabled: bool
    min_letters: int


@dataclass(frozen=True)
class Correction:
    heard: str
    name: str


@dataclass(frozen=True)
class Corrected:
    text: str
    corrections: tuple[Correction, ...] = ()
    ambiguous: tuple[str, ...] = ()


@dataclass(frozen=True)
class Hearing:
    text: str
    code: str
    names: tuple[str, ...]
    known: frozenset[str] = frozenset()


@dataclass(frozen=True)
class _Search:
    limits: ProperLimits
    blocked: frozenset[int]


def limits_from(section: dict) -> ProperLimits:
    """The bounds in data/stt.yaml (multilingual: proper); a missing section turns correction off."""
    return ProperLimits(enabled=bool(section.get("enabled", False)), min_letters=int(section.get("min_letters", 4)))


def configured_limits() -> ProperLimits:
    """The bounds the product runs with."""
    from transcription import config

    return limits_from((config().get("multilingual") or {}).get("proper") or {})


def known_words(code: str, apps: tuple[str, ...] = ()) -> frozenset[str]:
    """The words that are already a command in this language: verbs, known sites, the pack's own
    words and the installed apps. A heard word that is one of them is never rewritten."""
    return _known(code, apps)


@lru_cache(maxsize=16)
def _known(code: str, apps: tuple[str, ...]) -> frozenset[str]:
    from transcription.bias import pack_verbs, site_names

    words = set(pack_verbs(code)) | set(site_names(code)) | set(apps)
    fast = L.load(code).fast or {}
    for key in ("conjunctions", "fillers", "articles", "folder_words", "app_words"):
        words.update(str(word) for word in fast.get(key) or [])
    for key in ("aliases", "folders"):
        words.update(str(word) for word in (fast.get(key) or {}))

    return frozenset(L.fold(word) for word in words if str(word).strip())


@lru_cache(maxsize=8)
def _openers(code: str) -> tuple[tuple[str, ...], ...]:
    """The phrases that open a place a heard word is never rewritten in (data/proper.yaml)."""
    phrases = [phrase for category in _OPENERS for phrase in _section(code).get(category) or []]
    return tuple(tuple(L.fold(str(phrase)).split()) for phrase in phrases if str(phrase).strip())


@lru_cache(maxsize=8)
def _addresses(code: str) -> tuple[tuple[str, ...], ...]:
    """The phrases that mark an address: a clause that says one is left as it was heard."""
    phrases = [phrase for phrase in _section(code).get("address") or []]
    return tuple(tuple(L.fold(str(phrase)).split()) for phrase in phrases if str(phrase).strip())


@lru_cache(maxsize=8)
def _boundaries(code: str) -> frozenset[str]:
    fast = L.load(code).fast or {}
    return frozenset(word for phrase in fast.get("conjunctions") or [] for word in L.fold(str(phrase)).split())


@lru_cache(maxsize=32)
def _section(code: str) -> dict:
    with open(_DATA, encoding="utf-8") as stream:
        packs = yaml.safe_load(stream) or {}
    return packs.get(code) or {}


def correct(hearing: Hearing, limits: ProperLimits) -> Corrected:
    """The names the window shows, put back where the speech model mis-heard one.

    A heard span that is one letter away from exactly one grounded name, or is that name with two
    non-adjacent letters swapped, and is not already a command word, is rewritten; an unknown word
    is left as it is and one that matches two names is reported as ambiguous and not touched.
    """
    if not limits.enabled or not hearing.names or not hearing.text.strip() or not _section(hearing.code):
        return Corrected(hearing.text)

    tokens = list(_TOKEN.finditer(hearing.text))
    search = _Search(limits, _blocked(tokens, hearing))
    found = _candidates(tokens, hearing, search)
    kept, ambiguous = _confident(found, tokens)
    text, corrections = _rewrite(hearing.text, tokens, kept)

    return Corrected(text, tuple(corrections), ambiguous)


def _blocked(tokens: list, hearing: Hearing) -> frozenset[int]:
    """The tokens never rewritten: a value's placeholder, every word of a clause that says an
    address, and everything from a word that opens dictated text, a recipient, a password or a
    permission to the end of its clause (data/proper.yaml)."""
    blocked = set(_placeholders(hearing.text, tokens))
    addresses, openers = _addresses(hearing.code), _openers(hearing.code)
    for start, end in _clauses(tokens, hearing):
        if any(_starts(tokens, i, end, addresses) for i in range(start, end)):
            blocked.update(range(start, end))
            continue
        opener = next((i for i in range(start, end) if _starts(tokens, i, end, openers)), None)
        if opener is not None:
            blocked.update(range(opener, end))

    return frozenset(blocked)


def _clauses(tokens: list, hearing: Hearing) -> list[tuple[int, int]]:
    """[(first, end)] of the token spans between the pack's conjunctions and a pause."""
    boundaries = _boundaries(hearing.code)
    spans: list[tuple[int, int]] = []
    start = 0
    for index, token in enumerate(tokens):
        boundary = L.fold(token.group()) in boundaries
        pause = bool(_PAUSE.search(_before(hearing.text, tokens, index)))
        if index > start and (boundary or pause):
            spans.append((start, index))
            start = index + 1 if boundary else index
    spans.append((start, len(tokens)))

    return spans


def _placeholders(text: str, tokens: list) -> set[int]:
    spans = [(match.start(), match.end()) for match in _PLACEHOLDER.finditer(text)]
    return {index for index, token in enumerate(tokens) if any(start <= token.start() < end for start, end in spans)}


def _candidates(tokens: list, hearing: Hearing, search: _Search) -> _Found:
    """{(start, length): [name]} for every heard span one letter away from a grounded name whose
    differing word may be rewritten."""
    found: dict[tuple[int, int], list[str]] = {}
    words = [L.fold(token.group()) for token in tokens]
    exact: set[int] = set()
    for name in hearing.names:
        parts = [match.group() for match in _TOKEN.finditer(L.fold(name))]
        if not parts:
            continue
        for start in range(len(words) - len(parts) + 1):
            window = words[start:start + len(parts)]
            if window == parts:
                exact.update(range(start, start + len(parts)))
                continue
            difference = _one_letter_off(window, parts)
            if difference is None:
                continue
            at = start + difference
            too_short = len(tokens[at].group()) < search.limits.min_letters
            is_number = _differs_in_number(window[difference], parts[difference], hearing.code)
            if at in search.blocked or window[difference] in hearing.known or too_short or is_number:
                continue
            found.setdefault((start, len(parts)), []).append(name)

    return {span: names for span, names in found.items()
            if exact.isdisjoint(range(span[0], sum(span)))}


def _confident(found: _Found, tokens: list) -> tuple[_Kept, tuple[str, ...]]:
    """The spans that mean one name and do not overlap another, and the heard words that matched
    more than one name."""
    spans = sorted(found)
    kept: dict[tuple[int, int], str] = {}
    ambiguous: list[str] = []
    for span in spans:
        names = set(found[span])
        if len(names) > 1:
            ambiguous.append(_heard(tokens, span))
        elif not any(_overlaps(span, other) for other in spans if other != span):
            kept[span] = names.pop()

    return kept, tuple(ambiguous)


def _rewrite(text: str, tokens: list, kept: _Kept) -> tuple[str, list[Correction]]:
    pieces: list[str] = []
    corrections: list[Correction] = []
    cursor = 0
    for (start, length), name in sorted(kept.items()):
        pieces.append(text[cursor:tokens[start].start()])
        pieces.append(name)
        cursor = tokens[start + length - 1].end()
        corrections.append(Correction(_heard(tokens, (start, length)), name))
    pieces.append(text[cursor:])

    return "".join(pieces), corrections


def _one_letter_off(window: list[str], parts: list[str]) -> int | None:
    """The one word of the heard window that is a letter away from the name, or None when the
    window is not the name with exactly one word mis-heard."""
    if len(window) != len(parts):
        return None
    different = [index for index, (heard, part) in enumerate(zip(window, parts)) if heard != part]
    if len(different) != 1:
        return None

    return different[0] if _near(window[different[0]], parts[different[0]]) else None


def _differs_in_number(heard: str, name: str, code: str) -> bool:
    """Whether one is the plural of the other: "a document" was not misheard because "Documents" shows."""
    singular, plural = sorted((heard, name), key=len)

    return any(singular + ending == plural and not singular.endswith(ending)
               for ending in _section(code).get("plural") or ())


def _near(heard: str, name: str) -> bool:
    """Whether the heard word is the name with one letter missing, added or changed, or with two
    non-adjacent letters swapped ("Baliroche" for "Bariloche"). A short word that differs in its
    first letter is not: "how" is not "show"."""
    if heard == name or len(heard) < 3 or len(name) < 3 or abs(len(heard) - len(name)) > 1:
        return False
    if len(heard) == len(name):
        at = [index for index, (x, y) in enumerate(zip(heard, name)) if x != y]
        if _is_swapped_pair(heard, name, at):
            return True
    else:
        short, long_ = (heard, name) if len(heard) < len(name) else (name, heard)
        at = [index for index in range(len(long_)) if long_[:index] + long_[index + 1:] == short][:1]
    if len(at) != 1:
        return False

    return at[0] > 0 or max(len(heard), len(name)) >= 5


def _is_swapped_pair(heard: str, name: str, different: list[int]) -> bool:
    """Whether the heard word differs from the name in two non-adjacent letters swapped."""
    if len(different) != 2 or len(name) < _SWAP_MIN_LETTERS:
        return False
    first, second = different
    if second - first < 2:
        return False
    swapped = list(heard)
    swapped[first], swapped[second] = swapped[second], swapped[first]

    return "".join(swapped) == name


def _starts(tokens: list, index: int, end: int, phrases: tuple[tuple[str, ...], ...]) -> bool:
    return any(index + len(phrase) <= end
               and all(L.fold(tokens[index + k].group()) == phrase[k] for k in range(len(phrase)))
               for phrase in phrases)


def _overlaps(first: tuple[int, int], second: tuple[int, int]) -> bool:
    return not (first[0] + first[1] <= second[0] or second[0] + second[1] <= first[0])


def _heard(tokens: list, span: tuple[int, int]) -> str:
    return " ".join(tokens[span[0] + k].group() for k in range(span[1]))


def _before(text: str, tokens: list, index: int) -> str:
    return text[tokens[index - 1].end():tokens[index].start()] if index > 0 else ""
