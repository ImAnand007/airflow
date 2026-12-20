from __future__ import annotations

import difflib
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import lru_cache

from .. import lang as L
from ..grounding import words
from ..snapshot import Element, Snapshot
from . import settings

Locate = Callable[[str, bytes], tuple[float, float] | None]
PictureSource = Callable[[], bytes | None]

POINT_SIZE = 24.0
POINT_CENTER = 12
LABEL_LIMIT = 80
LABEL_OPTIONAL_KINDS = ("searchfield", "textfield", "textarea", "securefield", "combobox")


@dataclass(frozen=True)
class Found:
    """A target on the screen: an element, or a point inside a seen element."""

    element_id: int
    point: tuple[int, int] | None = None

    def target(self) -> str:
        """The action-line form of this target, as the executor reads it."""
        if self.point is None:
            return f"#{self.element_id}"
        return f"#{self.element_id} {self.point[0]} {self.point[1]}"


class Resolver:
    def __init__(self, locate: Locate | None = None, take_picture: PictureSource | None = None) -> None:
        self._locate = locate
        self._take_picture = take_picture

    def find(self, description: str, snapshot: Snapshot) -> Found | None:
        """The element a description names on this screen, from the tree first, then the pixels."""
        found = self._from_tree(description, snapshot)
        if found is not None:
            return found
        return self._from_picture(description, snapshot)

    def _from_tree(self, description: str, snapshot: Snapshot) -> Found | None:
        tokens = words(description).split()
        if not tokens:
            return None
        ordinal, rest = _take_ordinal(tokens)
        kinds, rest = _take_roles(rest)
        query = " ".join(_without_articles(rest))
        matches = _label_matches(_candidates(snapshot, kinds), query)
        if not matches and query:
            matches = _label_matches(_labelled(snapshot), query)
        chosen = _pick(matches, ordinal)

        return None if chosen is None else Found(element_id=chosen.id)

    def _from_picture(self, description: str, snapshot: Snapshot) -> Found | None:
        if self._locate is None or self._take_picture is None:
            return None
        picture = self._take_picture()
        if not picture:
            return None
        point = self._locate(description, picture)
        if point is None:
            return None

        element = _point_element(snapshot, description, point)
        snapshot.add([element])
        return Found(element_id=element.id, point=(POINT_CENTER, POINT_CENTER))


def _candidates(snapshot: Snapshot, kinds: set[str]) -> list[Element]:
    usable = [element for element in snapshot.elements if element.enabled and not element.offscreen]
    if kinds:
        chosen = [element for element in usable if element.kind in kinds]
        if chosen:
            return chosen
    return [element for element in usable if element.label or element.kind in LABEL_OPTIONAL_KINDS]


def _labelled(snapshot: Snapshot) -> list[Element]:
    return [element for element in snapshot.elements
            if element.enabled and not element.offscreen and element.label]


def _label_matches(candidates: list[Element], query: str) -> list[Element]:
    if not query:
        return list(candidates)
    normalized = {element.id: words(element.label) for element in candidates}
    close = difflib.get_close_matches(words(query), list(normalized.values()), n=len(normalized),
                                      cutoff=settings.minimum_label_similarity())
    if not close:
        return []
    chosen = set(close)

    return [element for element in candidates if normalized[element.id] in chosen]


def _pick(matches: list[Element], ordinal: int) -> Element | None:
    if not matches:
        return None
    if ordinal == 0:
        return matches[0]
    if ordinal > 0:
        return matches[ordinal - 1] if ordinal <= len(matches) else None
    return matches[ordinal] if len(matches) >= -ordinal else None


def _point_element(snapshot: Snapshot, description: str, point: tuple[float, float]) -> Element:
    x, y = float(point[0]), float(point[1])
    return Element(id=len(snapshot.elements) + 1, role="AXButton", kind="button",
                   label=description.strip()[:LABEL_LIMIT], seen=True,
                   frame=[x - POINT_CENTER, y - POINT_CENTER, POINT_SIZE, POINT_SIZE])


def _take_ordinal(tokens: Sequence[str]) -> tuple[int, list[str]]:
    ordinals = _ordinals()
    for index, token in enumerate(tokens):
        if token in ordinals:
            return ordinals[token], list(tokens[:index]) + list(tokens[index + 1:])
    return 0, list(tokens)


def _take_roles(tokens: Sequence[str]) -> tuple[set[str], list[str]]:
    remaining = list(tokens)
    kinds: set[str] = set()
    for phrase, kind in _role_phrases():
        index = _find_phrase(remaining, phrase)
        if index is None:
            continue
        kinds.add(kind)
        del remaining[index:index + len(phrase)]
    return kinds, remaining


def _find_phrase(tokens: Sequence[str], phrase: tuple[str, ...]) -> int | None:
    for index in range(len(tokens) - len(phrase) + 1):
        if tuple(tokens[index:index + len(phrase)]) == phrase:
            return index
    return None


def _without_articles(tokens: Sequence[str]) -> list[str]:
    articles = _articles()

    return [token for token in tokens if token not in articles]


@lru_cache(maxsize=1)
def _ordinals() -> dict[str, int]:
    out: dict[str, int] = {}
    for code in L.fallbacks():
        for word, value in (L.load(code).fast.get("ordinals") or {}).items():
            out.setdefault(L.fold(str(word)), int(value))
    return out


@lru_cache(maxsize=1)
def _articles() -> frozenset[str]:
    out: set[str] = set()
    for code in L.fallbacks():
        out.update(L.fold(str(word)) for word in (L.load(code).fast.get("articles") or []))
    return frozenset(out)


@lru_cache(maxsize=1)
def _role_phrases() -> tuple[tuple[tuple[str, ...], str], ...]:
    out: dict[tuple[str, ...], str] = {}
    for code in L.fallbacks():
        block = L.document(code).get("realtime")
        roles = block.get("roles") if isinstance(block, dict) else None
        for kind, phrases in (roles or {}).items():
            for phrase in phrases:
                out.setdefault(tuple(words(str(phrase)).split()), str(kind))

    return tuple(sorted(out.items(), key=lambda item: len(item[0]), reverse=True))
