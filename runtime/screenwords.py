from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache

from .axtree import Element, Snapshot, plain
from .lang import available, fold

# A domain a window shows: at least one dot with letters after it ("example.com", "www.example.com").
_DOMAIN = re.compile(r"(?:[0-9a-z](?:[0-9a-z-]*[0-9a-z])?\.)+[a-z]{2,}", re.I)
# A word as a name is spelled: letters and digits, accents kept.
_WORD = re.compile(r"[0-9A-Za-z\u00c0-\u024f]+")
# How one window label separates its parts: "Bariloche - Wikipedia", "Notas | Título".
_PART = re.compile(r"\s*[|·:»•]+\s*|\s+-\s+")
NAME_WORD_LIMIT = 4        # a name is a few words ("San Carlos de Bariloche"), not a whole sentence


@dataclass(frozen=True)
class ScreenWordLimits:
    kinds: frozenset[str]
    max_labels: int
    min_characters: int
    max_characters: int
    max_names: int = 0
    name_min_letters: int = 0


def limits_from(section: dict) -> ScreenWordLimits:
    """The bounds in data/stt.yaml (multilingual: screen_words); a missing section takes no label."""
    names = section.get("names") or {}
    return ScreenWordLimits(kinds=frozenset(section.get("kinds") or ()), max_labels=int(section.get("max_labels", 0)),
                            min_characters=int(section.get("min_characters", 1)),
                            max_characters=int(section.get("max_characters", 0)),
                            max_names=int(names.get("max", 0)), name_min_letters=int(names.get("min_letters", 0)))


def configured_limits() -> ScreenWordLimits:
    """The bounds the product runs with."""
    from transcription import config

    return limits_from((config().get("multilingual") or {}).get("screen_words") or {})


def is_sayable(element: Element, label: str, limits: ScreenWordLimits) -> bool:
    """Whether a label is a name a user may say: a visible control of an allowed kind, not a secret,
    not a link to another site, short enough to be a name and with at least one letter."""
    if element.kind not in limits.kinds or element.secure or element.offscreen or element.leaves or element.seen:
        return False

    has_letter = any(character.isalpha() for character in label)
    return has_letter and limits.min_characters <= len(label) <= limits.max_characters


def is_a_name(label: str, min_letters: int) -> bool:
    """Whether a label reads as a name worth grounding the speech model against: a domain, a single
    capitalised word ("Bariloche") or a short phrase with a capitalised word after the first
    ("San Carlos de Bariloche")."""
    if min_letters <= 0:
        return False

    if _DOMAIN.search(label):
        return _DOMAIN.fullmatch(label) is not None

    words = _WORD.findall(label)
    if not words or len(words) > NAME_WORD_LIMIT:
        return False
    if len(words) == 1:
        return len(words[0]) >= min_letters and words[0][:1].isupper()

    return any(len(word) >= min_letters and word[:1].isupper() for word in words[1:])


def is_ambiguous_name(name: str) -> bool:
    """Whether a bare name is the word part of a site the catalogue only names with its domain
    ("example" for example.com): what the user means by it is not certain, so it is not grounded. The
    names come from the existing catalogue loader (data/sites.yaml)."""
    from transcription.bias import surface

    folded = surface(name).strip()
    known = _known_site_names()
    if not folded or " " in folded or folded in known:
        return False

    return any(site_name.startswith(folded + ".") for site_name in known)


@lru_cache(maxsize=1)
def _known_site_names() -> frozenset[str]:
    """The known site names, folded, from data/sites.yaml (transcription.bias: site_names)."""
    from transcription.bias import site_names

    return frozenset(fold(name) for code in available() for name in site_names(code))


def grounded_names(snapshot: Snapshot, limits: ScreenWordLimits, taken: set[str]) -> list[str]:
    """The names the window shows besides its controls (its title and its static texts), each once
    and at most `max_names`, skipping what `taken` already holds and every ambiguous one."""
    if limits.max_names <= 0 or not limits.kinds:
        return []

    names: list[str] = []
    seen = set(taken)
    parts = (part for label in (snapshot.window, *snapshot.texts) for part in _PART.split(label))
    for part in parts:
        name = " ".join(plain(part).split())
        folded = fold(name)
        if folded in seen or not _is_groundable(name, limits):
            continue

        seen.add(folded)
        names.append(name)
        if len(names) >= limits.max_names:
            break

    return names


def _is_groundable(name: str, limits: ScreenWordLimits) -> bool:
    """Whether the window's own text is a name of the right length that means one thing."""
    if not limits.min_characters <= len(name) <= limits.max_characters:
        return False

    return is_a_name(name, limits.name_min_letters) and not is_ambiguous_name(name)


def screen_words(snapshot: Snapshot | None, limits: ScreenWordLimits) -> list[str]:
    """The labels of the window in front a user may say, in screen order, each once, at most
    `max_labels`; then, if room is left, the names it shows besides its controls, at most `max_names`."""
    if snapshot is None or not limits.kinds:
        return []

    labels: list[str] = []
    taken: set[str] = set()
    for element in snapshot.elements:
        label = " ".join(plain(element.label).split())
        if len(labels) >= limits.max_labels:
            break
        if fold(label) in taken or not is_sayable(element, label, limits):
            continue
        taken.add(fold(label))
        labels.append(label)

    room = limits.max_labels - len(labels)
    if room > 0:
        labels.extend(grounded_names(snapshot, limits, taken)[:room])

    return labels
