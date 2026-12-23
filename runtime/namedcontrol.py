from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache

from . import lang as L
from .actions import Action
from .grounding import words
from .phrases import PhraseIndex
from .playback import TOKEN, ends
from .rows import ROW_KINDS
from .snapshot import Element, Snapshot

PRESSED = frozenset({"button", "link", "tab", "menubutton", "popup", "checkbox", "radio", "switch", "disclosure", "row",
                     "cell", "icon", "combobox"})
OPENED = PRESSED - {"checkbox", "radio", "switch"}
TICKED = frozenset({"checkbox", "radio", "switch"})
SAID_ALONE = frozenset({"button", "tab"})
CELL_JOINT = " | "
_POSSESSIVE = re.compile(r"['’]s$")


@dataclass(frozen=True)
class NamedWords:
    openings: PhraseIndex                                       # courtesy before the request
    fillers: PhraseIndex
    verbs: tuple[tuple[PhraseIndex, frozenset[str]], ...]       # with the kinds of control each group works
    kinds: PhraseIndex                                          # what a control is called: "the share button"
    articles: frozenset[str]


@lru_cache(maxsize=None)
def named_words(code: str) -> NamedWords:
    """The words that ask for a control by its name in one language, read once."""
    fast = L.load(code).fast or {}
    block = fast.get("named_controls") or {}

    return NamedWords(
        openings=_phrases([*(fast.get("open_prefixes") or ()), *(fast.get("fillers") or ())]),
        fillers=_phrases(fast.get("fillers")),
        verbs=tuple((_phrases(block.get(key)), kinds) for key, kinds in
                    (("tick", TICKED), ("open", OPENED), ("press", PRESSED))),
        kinds=_phrases(block.get("kinds")),
        articles=frozenset(L.fold(str(word)) for word in fast.get("articles") or ()),
    )


def action_for(text: str, code: str, snapshot: Snapshot) -> Action | None:
    """The press of the only control in view whose whole name was said, or None.

    Only a name that is the same letter by letter counts, and only when one control has it: anything else is for a
    model. A name said with no verb is a button's or a tab's.
    """
    if snapshot.context_menu or snapshot.dialog or snapshot.scope:
        return None

    known = named_words(code)
    tokens = [L.fold(token) for token in TOKEN.findall(text)]
    for name, kinds in _readings(tokens, known):
        found = [element for element in snapshot.elements
                 if element.kind in kinds and _can_be_worked(element) and _is_called(element, name, known)]
        if len(found) == 1:
            return _press(found[0])

    return None


def _readings(tokens: list[str], known: NamedWords) -> list[tuple[Sequence[str], frozenset[str]]]:
    """Every (name, kinds of control) these words can mean, the most literal first."""
    readings: list[tuple[Sequence[str], frozenset[str]]] = [(tokens, SAID_ALONE)]
    start = 0
    while start < len(tokens):
        for verbs, kinds in known.verbs:
            if width := verbs.width_at(tokens, start):
                readings.append((tokens[start + width:], kinds))
        courtesy = known.openings.width_at(tokens, start)
        if not courtesy:
            break
        start += courtesy
        readings.append((tokens[start:], SAID_ALONE))

    return [(name, kinds) for name, kinds in readings if name]


def _can_be_worked(element: Element) -> bool:
    """Whether it can be pressed where it is; one that is ticked already is not ticked again."""
    is_there = element.enabled and not element.offscreen and not element.seen and element.handle is not None

    return is_there and not element.secure and not (element.kind in TICKED and element.selected)


def _is_called(element: Element, name: Sequence[str], known: NamedWords) -> bool:
    label = _plain(words(element.label.split(CELL_JOINT, 1)[0]).split(), known)
    said = _plain(words(" ".join(name)).split(), known)
    owner = _plain([_POSSESSIVE.sub("", token) for token in name], known)

    return bool(label) and label in (said, *_without_kind(said, known), *_without_kind(owner, known))


def _without_kind(said: tuple[str, ...], known: NamedWords) -> list[tuple[str, ...]]:
    """What is left of "share button" and of "button share" without the word for what it is."""
    first, last = known.kinds.width_at(said, 0), ends(list(said), known.kinds)

    return [said[first:]] * bool(first) + [said[:-last]] * bool(last)


def _plain(tokens: Sequence[str], known: NamedWords) -> tuple[str, ...]:
    said = [token for token in tokens if token not in known.articles]
    while said and (width := ends(said, known.fillers)):
        said = said[:-width]

    return tuple(said)


def _press(element: Element) -> Action:
    """Open an item of a list of an app, and press anything else."""
    is_item = element.kind in ROW_KINDS and not element.in_web and bool(element.frame)

    return Action("open" if is_item else "press", target=element.id)


def _phrases(entries: Sequence[str] | None) -> PhraseIndex:
    said = {tuple(L.fold(str(entry)).split()) for entry in entries or ()}

    return PhraseIndex(sorted((phrase for phrase in said if phrase), key=len, reverse=True))
