from __future__ import annotations

import os
import re
from collections.abc import Iterator
from dataclasses import dataclass
from functools import cache

import yaml

from . import lang
from .modenames import ModeNames
from .phrases import PhraseIndex

_DATA = os.path.join(lang.ROOT, "data", "negation.yaml")
_TOKEN = re.compile(rf"{lang.WORD_PATTERN}(?:['’‘ʼʹ`´]{lang.WORD_PATTERN})*")
_PAUSE = re.compile(r"[.,;!?]")
# Up to this many words beside a prohibition ask for nothing: "I don't want", "hold on, don't send it".
_ASIDE_WORDS = 2
# The letters two forms of a verb share ("borrá", "borres"); a word no longer than them is a pronoun or an article.
_STEM_LETTERS = 3
_APOSTROPHES = str.maketrans({"’": "'", "‘": "'", "ʼ": "'", "ʹ": "'", "`": "'", "´": "'"})


@dataclass(frozen=True)
class Guard:
    holds: bool
    is_dangerous: bool = False
    reply: str = ""
    corrected: str = ""


@dataclass(frozen=True)
class _Words:
    negators: PhraseIndex
    correction: str
    restart: frozenset[str]
    boundaries: frozenset[str]
    dictation: tuple[tuple[str, ...], ...]
    fillers: tuple[tuple[str, ...], ...]
    modes: ModeNames
    danger: frozenset[str]
    negated_reply: str
    dangerous_reply: str
    partial_reply: str


def _fold(token: str) -> str:
    return lang.fold(token).translate(_APOSTROPHES)


def _normalize(text: str) -> str:
    return re.sub(r"(?<=\w)\s+(?=['’‘ʼ]?[tT]\b)", "", text)


def _phrases(entries: list[str]) -> tuple[tuple[str, ...], ...]:
    return tuple(tuple(_fold(entry).split()) for entry in entries if entry.strip())


@cache
def _base_packs() -> dict[str, dict]:
    with open(_DATA, encoding="utf-8") as stream:
        return yaml.load(stream, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))


def language_terms(code: str) -> dict:
    """Return the negation terms for this language alone, before multilingual fallback."""
    if code in _base_packs():
        return _base_packs()[code]
    return lang.document(code)["negation"]


def _words(code: str) -> _Words:
    return _known_words(code if code in lang.available() else "")


@cache
def _known_words(code: str) -> _Words:
    packs = _base_packs().copy()
    if code and code not in packs:
        packs[code] = language_terms(code)

    sections = [section for section in packs.values() if isinstance(section, dict)]
    primary = packs.get(code, packs["en"])
    available = set(lang.available())
    fast_packs = [lang.load(name).fast for name in packs if name in available]
    conjunctions = {
        word for fast in fast_packs for phrase in _phrases(fast["conjunctions"]) for word in phrase
    }
    fillers = tuple(phrase for fast in fast_packs for phrase in _phrases(fast["fillers"]))
    replies = primary["replies"]
    labels = lang.risk_words(code) if code in available else frozenset()

    def collect_words(key: str) -> frozenset[str]:
        return frozenset(_fold(word) for section in sections for word in section[key])

    def collect_phrases(key: str) -> tuple[tuple[str, ...], ...]:
        return tuple(phrase for section in sections for phrase in _phrases(section[key]))

    return _Words(
        negators=PhraseIndex(collect_phrases("negators")),
        correction=_fold(primary["correction"]),
        restart=collect_words("restart"),
        boundaries=collect_words("boundaries") | conjunctions,
        dictation=collect_phrases("dictation"),
        fillers=fillers,
        modes=ModeNames.of({key: tuple(phrase for pack in _base_packs().values() for phrase in _phrases(pack["modes"][key]))
                            for key in ("names", "switches", "openers", "closers")}, fillers),
        danger=collect_words("danger") | labels,
        negated_reply=replies["negated"],
        dangerous_reply=replies["dangerous"],
        partial_reply=replies["partial"],
    )


def _clauses(text: str, known: _Words) -> Iterator[tuple[str, ...]]:
    for clause in _clause_tokens(text, known):
        yield _folded(clause)


def _folded(clause: tuple[re.Match[str], ...]) -> tuple[str, ...]:
    return tuple(_fold(token.group()) for token in clause)


def _clause_tokens(text: str, known: _Words) -> Iterator[tuple[re.Match[str], ...]]:
    clause: list[re.Match[str]] = []
    end = 0
    for match in _TOKEN.finditer(text):
        word = _fold(match.group())
        boundary = word in known.boundaries
        pause = _PAUSE.search(text[end:match.start()]) and _folded(tuple(clause)) != (known.correction,)
        if clause and (boundary or pause):
            yield tuple(clause)
            clause.clear()

        if not boundary:
            clause.append(match)
        end = match.end()

    if clause:
        yield tuple(clause)


def _without_fillers(clause: tuple[str, ...], known: _Words) -> tuple[str, ...]:
    while filler := next((phrase for phrase in known.fillers if clause[:len(phrase)] == phrase), None):
        clause = clause[len(filler):]

    return clause


def _without_mode_names(text: str, known: _Words) -> str:
    """The text at the same length with the names of modes blanked where they are asked for, not forbidden."""
    if not known.modes.names.occurs_in(_folded_words(text)):
        return text

    clauses = [clause for clause in _clause_tokens(text, known) if _without_fillers(_folded(clause), known)]
    for clause in clauses:
        named = known.modes.asked_in(_folded(clause), is_whole_request=len(clauses) == 1)
        if named:
            start, end = clause[named][0].start(), clause[named][-1].end()
            text = text[:start] + "_" * (end - start) + text[end:]

    return text


def _is_dictation(clause: tuple[str, ...], known: _Words) -> bool:
    clause = _without_fillers(clause, known)
    prefix = next((phrase for phrase in known.dictation if clause[:len(phrase)] == phrase), None)
    if not prefix:
        return False

    content = clause[len(prefix):]
    if known.danger.isdisjoint(content):
        return True

    return not known.negators.occurs_in(content[1:])


def should_wait(text: str, code: str) -> bool:
    """Keep risk and possible corrections out of speculative routing and drafts."""
    return names_risk(text, code) or negates(text, code)


def negates(text: str, code: str) -> bool:
    """Whether any word takes something back or forbids it."""
    known = _words(code)

    return known.negators.occurs_in(_folded_words(_without_mode_names(_normalize(text), known)))


def dictates(text: str, code: str) -> bool:
    """Whether any words are those that open a dictated text."""
    return PhraseIndex(_words(code).dictation).occurs_in(_folded_words(text))


def names_risk(text: str, code: str) -> bool:
    """Whether any word is one of the safety gate: sending, deleting, paying, passwords or the terminal."""
    return not _words(code).danger.isdisjoint(_folded_words(text))


def _folded_words(text: str) -> tuple[str, ...]:
    return tuple(_fold(token) for token in _TOKEN.findall(_normalize(text)))


def partial_reply(code: str) -> str:
    """Explain that an earlier action already happened."""
    return _words(code).partial_reply


def guard(text: str, code: str) -> Guard:
    """Hold ambiguous commands, allowing only a clear leading restart or dictated content."""
    known = _words(code)
    said = _normalize(text)
    text = _without_mode_names(said, known)
    tokens = list(_TOKEN.finditer(text))
    words = tuple(_fold(token.group()) for token in tokens)
    if not known.negators.occurs_in(words):
        return Guard(False)

    if len(words) > 1 and words[0] == known.correction and words[1] in known.restart:
        gap = text[tokens[0].end():tokens[1].start()]
        if _PAUSE.search(gap) and known.danger.isdisjoint(words) and not known.negators.occurs_in(words[1:]):
            return Guard(False, corrected=said[tokens[1].start():])

    holds = False
    for clause in _clauses(text, known):
        if not known.negators.occurs_in(clause) or _is_dictation(clause, known):
            continue

        holds = True
        if not known.danger.isdisjoint(clause):
            return Guard(True, True, known.dangerous_reply)

    return Guard(holds, reply=known.negated_reply if holds else "")


def asks_within_limits(text: str, code: str) -> bool:
    """Whether the words ask for something and also forbid something else, so nothing is taken back.

    It fails closed: a bare "no", a forbidden risk with hardly a word beside it, a risk named after a
    prohibition and a risk the same words ask for and forbid are not limits.
    """
    known = _words(code)
    text = _without_mode_names(_normalize(text), known)
    if re.search(rf"\b{re.escape(known.correction)}\s*(?:{_PAUSE.pattern}|$)", _fold(text)):
        return False

    asked: list[str] = []
    forbidden: list[str] = []
    for clause in _clauses(text, known):
        request, limit = _request_and_limit(clause, known)
        if forbidden and not known.danger.isdisjoint(request):
            return False
        asked.extend(request)
        forbidden.extend(limit)

    aside = 0 if known.danger.isdisjoint(forbidden) else _ASIDE_WORDS

    return bool(forbidden) and len(asked) > aside and not _is_the_same_risk(asked, forbidden, known)


def _request_and_limit(clause: tuple[str, ...], known: _Words) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """What a clause asks for and what it forbids, without the word that negates it."""
    if _is_dictation(clause, known):
        return clause, ()

    clause = _without_fillers(clause, known)
    start = next((index for index in range(len(clause)) if known.negators.width_at(clause, index)), None)
    if start is None:
        return clause, ()

    limit = clause[start + known.negators.width_at(clause, start):]
    only_forbids = start <= _ASIDE_WORDS or not known.danger.isdisjoint(limit)

    return () if only_forbids else clause[:start], limit


def _is_the_same_risk(asked: list[str], forbidden: list[str], known: _Words) -> bool:
    """Whether what is forbidden adds nothing to a risk that was asked for ("send it, don't send it")."""
    stems = {word[:_STEM_LETTERS] for word in known.danger.intersection(asked)}
    repeated = {word for word in known.danger.intersection(forbidden) if word[:_STEM_LETTERS] in stems}

    return bool(repeated) and all(word in repeated or word in asked or len(word) <= _STEM_LETTERS
                                  for word in forbidden)
