from __future__ import annotations

import os
import re
from collections.abc import Iterator
from dataclasses import dataclass
from functools import lru_cache

import yaml

from . import lang

_DATA = os.path.join(lang.ROOT, "data", "negation.yaml")
_TOKEN = re.compile(r"\w+(?:['’]\w+)*")
_PAUSE = re.compile(r"[.,;!?]")


@dataclass(frozen=True)
class Guard:
    holds: bool
    is_dangerous: bool = False
    reply: str = ""
    corrected: str = ""


@dataclass(frozen=True)
class _Words:
    negators: frozenset[str]
    correction: str
    restart: frozenset[str]
    boundaries: frozenset[str]
    dictation: tuple[tuple[str, ...], ...]
    fillers: tuple[tuple[str, ...], ...]
    danger: frozenset[str]
    negated_reply: str
    dangerous_reply: str
    partial_reply: str


def _fold(token: str) -> str:
    return lang.fold(token).replace("’", "'")


def _phrases(entries: list[str]) -> tuple[tuple[str, ...], ...]:
    return tuple(tuple(_fold(entry).split()) for entry in entries if entry.strip())


@lru_cache(maxsize=8)
def _words(code: str) -> _Words:
    with open(_DATA, encoding="utf-8") as stream:
        packs = yaml.safe_load(stream)

    section = packs.get(code, packs["en"])
    fast = lang.load(code if code in packs else "en").fast
    conjunctions = {word for phrase in _phrases(fast["conjunctions"]) for word in phrase}
    replies = section["replies"]

    return _Words(
        negators=frozenset(map(_fold, section["negators"])),
        correction=_fold(section["correction"]),
        restart=frozenset(map(_fold, section["restart"])),
        boundaries=frozenset(map(_fold, section["boundaries"])) | conjunctions,
        dictation=_phrases(section["dictation"]),
        fillers=_phrases(fast["fillers"]),
        danger=frozenset(map(_fold, section["danger"])),
        negated_reply=replies["negated"],
        dangerous_reply=replies["dangerous"],
        partial_reply=replies["partial"],
    )


def _clauses(text: str, known: _Words) -> Iterator[tuple[str, ...]]:
    clause: list[str] = []
    end = 0
    for match in _TOKEN.finditer(text):
        word = _fold(match.group())
        boundary = word in known.boundaries
        pause = _PAUSE.search(text[end:match.start()]) and clause != [known.correction]
        if clause and (boundary or pause):
            yield tuple(clause)
            clause.clear()

        if not boundary:
            clause.append(word)
        end = match.end()

    if clause:
        yield tuple(clause)


def _is_dictation(clause: tuple[str, ...], known: _Words) -> bool:
    while filler := next((phrase for phrase in known.fillers if clause[:len(phrase)] == phrase), None):
        clause = clause[len(filler):]

    prefix = next((phrase for phrase in known.dictation if clause[:len(phrase)] == phrase), None)
    if not prefix:
        return False

    content = clause[len(prefix):]
    if known.danger.isdisjoint(content):
        return True

    return known.negators.isdisjoint(content[1:])


def should_wait(text: str, code: str) -> bool:
    """Keep risk and possible corrections out of speculative routing and drafts."""
    known = _words(code)
    sensitive = known.negators | known.danger

    return any(_fold(token) in sensitive for token in _TOKEN.findall(text))


def partial_reply(code: str) -> str:
    """Explain that an earlier action already happened."""
    return _words(code).partial_reply


def guard(text: str, code: str) -> Guard:
    """Hold ambiguous commands, allowing only a clear leading restart or dictated content."""
    known = _words(code)
    tokens = list(_TOKEN.finditer(text))
    words = [_fold(token.group()) for token in tokens]
    if known.negators.isdisjoint(words):
        return Guard(False)

    if len(words) > 1 and words[0] == known.correction and words[1] in known.restart:
        gap = text[tokens[0].end():tokens[1].start()]
        if _PAUSE.search(gap) and known.danger.isdisjoint(words) and known.negators.isdisjoint(words[1:]):
            return Guard(False, corrected=text[tokens[1].start():])

    holds = False
    for clause in _clauses(text, known):
        if known.negators.isdisjoint(clause) or _is_dictation(clause, known):
            continue

        holds = True
        if not known.danger.isdisjoint(clause):
            return Guard(True, True, known.dangerous_reply)

    return Guard(holds, reply=known.negated_reply if holds else "")
