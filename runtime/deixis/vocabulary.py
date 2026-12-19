from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

from .. import lang as L
from .enums import Deed


@dataclass(frozen=True)
class Vocabulary:
    pointing: tuple[tuple[str, ...], ...]               # "esto", "that one"; longest first
    nouns: frozenset[str]                               # "este archivo", "that button"
    carried: frozenset[str]                             # "paste it here": what an earlier clause took
    deeds: tuple[tuple[tuple[str, ...], Deed], ...]     # verb phrase and what it asks; longest first


def _phrase(text: object) -> tuple[str, ...]:
    return tuple(L.fold(str(text)).split())


def _deeds(fast: dict) -> list[tuple[tuple[str, ...], Deed]]:
    """Every verb that opens what it points at (the pack's `verbs.open`) and the verbs of
    `deixis.deeds`, which are words of the pack's `verbs` lists too."""
    deeds = [(_phrase(verb), Deed.OPEN) for verb in (fast.get("verbs") or {}).get("open") or []]
    for deed, verbs in ((fast.get("deixis") or {}).get("deeds") or {}).items():
        deeds.extend((_phrase(verb), Deed(deed)) for verb in verbs or [])
    return [(phrase, deed) for phrase, deed in deeds if phrase]


@lru_cache(maxsize=None)
def vocabulary(code: str) -> Vocabulary:
    """The pointing words of one language pack, read once."""
    fast = L.load(code).fast
    section = fast.get("deixis") or {}
    pointing = [phrase for phrase in (_phrase(word) for word in section.get("words") or []) if phrase]
    return Vocabulary(
        pointing=tuple(sorted(pointing, key=len, reverse=True)),
        nouns=frozenset(L.fold(str(noun)) for noun in section.get("nouns") or []),
        carried=frozenset(L.fold(str(word)) for word in section.get("carried") or []),
        deeds=tuple(sorted(_deeds(fast), key=lambda entry: len(entry[0]), reverse=True)),
    )
