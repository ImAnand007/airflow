from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache

from . import lang as L
from .actions import Action
from .commandwords import with_clitics
from .grounding import words
from .phrases import PhraseIndex
from .playback import TOKEN, ends
from .rows import ROW_KINDS
from .spokenpattern import every_wording
from .snapshot import Element, Snapshot

PRESSED = frozenset({"button", "link", "tab", "menubutton", "popup", "checkbox", "radio", "switch", "disclosure", "row",
                     "cell", "icon", "combobox"})
OPENED = PRESSED - {"checkbox", "radio", "switch"}
TICKED = frozenset({"checkbox", "radio", "switch"})
SAID_ALONE = frozenset({"button", "tab"})
KINDS_CALLED = {"checkbox": TICKED, "row": frozenset(ROW_KINDS), "popup": frozenset({"popup", "menubutton"}),
                "other": frozenset()}
CELL_JOINT = " | "
FEWEST_WORDS_BEFORE = 2             # "the new one" says too little: it would be any control with "new" in its name
FEWEST_LETTERS = 4
_POSSESSIVE = re.compile(r"['’]s$")


@dataclass(frozen=True)
class NamedWords:
    openings: PhraseIndex                                       # courtesy before the request
    fillers: PhraseIndex
    verbs: tuple[tuple[PhraseIndex, frozenset[str]], ...]       # with the kinds of control each group works
    kinds: PhraseIndex                                          # what a control is called: "the share button"
    of_kind: tuple[tuple[PhraseIndex, frozenset[str]], ...]     # ... and which controls each of those words means
    ordinals: dict[str, int]
    told_by: PhraseIndex                                        # "el que dice ...", before a part of the name
    told_after: PhraseIndex                                     # "the ... one", after it
    articles: frozenset[str]


@lru_cache(maxsize=None)
def named_words(code: str) -> NamedWords:
    """The words that ask for a control by its name in one language, read once."""
    fast = L.load(code).fast or {}
    block = fast.get("named_controls") or {}
    kinds = block.get("kinds") or {}
    clitics = (L.document(code).get("commands") or {}).get("clitics") or ()

    return NamedWords(
        openings=_phrases([*(fast.get("open_prefixes") or ()), *(fast.get("fillers") or ())]),
        fillers=_phrases(fast.get("fillers")),
        verbs=tuple((_phrases(with_clitics(block.get(key) or (), clitics)), kinds) for key, kinds in
                    (("tick", TICKED), ("open", OPENED), ("press", PRESSED))),
        kinds=_phrases([word for said in kinds.values() for word in said]),
        of_kind=tuple((_phrases(said), KINDS_CALLED.get(name, frozenset({name}))) for name, said in kinds.items()),
        ordinals={L.fold(str(word)): int(nth) for word, nth in (fast.get("ordinals") or {}).items()},
        told_by=_phrases(block.get("told_by")),
        told_after=_phrases(block.get("told_after")),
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

    return _told_apart(tokens, known, snapshot)


def _told_apart(tokens: list[str], known: NamedWords, snapshot: Snapshot) -> Action | None:
    """The press of the control told by a part of its name, or by what it is and its place, when only one fits."""
    usable = [element for element in snapshot.elements if element.kind in PRESSED and _can_be_worked(element)]
    for name, kinds in _readings(tokens, known)[1:]:
        if kinds is SAID_ALONE:
            continue
        if part := _part_told(name, known):
            found = {element.label: element for element in usable
                     if element.kind in kinds and _holds(element, part, known)}
            return _press(next(iter(found.values()))) if len(found) == 1 else None
        if (element := _nth_of_kind(name, known, usable)) is not None:
            return _press(element)

    return None


def _part_told(name: Sequence[str], known: NamedWords) -> tuple[str, ...]:
    before, after = known.told_by.width_at(name, 0), ends(list(name), known.told_after)
    part = _plain(name[before:] if before else name[:len(name) - after] if after else (), known)
    is_enough = sum(map(len, part)) >= FEWEST_LETTERS and (before or len(part) >= FEWEST_WORDS_BEFORE)

    return part if is_enough else ()


def _holds(element: Element, part: tuple[str, ...], known: NamedWords) -> bool:
    label = _plain(words(element.label).split(), known)

    return any(label[start:start + len(part)] == part for start in range(len(label) - len(part) + 1))


def _nth_of_kind(name: Sequence[str], known: NamedWords, usable: list[Element]) -> Element | None:
    """The second button, or the checkbox when there is one: of the page when a page is in front."""
    said = [token for token in name if token not in known.articles]
    nth = known.ordinals.get(said[0], 0) if said else 0
    called = _plain(said[1:] if nth else said, known)
    kinds = next((kinds for phrases, kinds in known.of_kind if phrases.width_at(called, 0) == len(called) > 0), None)
    if not kinds or (nth < 0 and kinds & ROW_KINDS):
        return None

    of_kind = [element for element in usable if element.kind in kinds]
    of_kind = [element for element in of_kind if element.in_web] or of_kind
    if not nth:
        return of_kind[0] if len(of_kind) == 1 else None

    return of_kind[nth - 1 if nth > 0 else nth] if len(of_kind) >= abs(nth) else None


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
    said = {tuple(L.fold(wording).split()) for entry in entries or () for wording in every_wording(str(entry))}

    return PhraseIndex(sorted((phrase for phrase in said if phrase), key=len, reverse=True))
