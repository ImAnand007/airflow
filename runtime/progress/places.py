from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

from ..actions import Action
from ..picturepreview import THUMBNAIL
from ..snapshot import Element, Snapshot
from ..surface import SURFACE_KIND
from ..widget import is_stateful
from .stagnation import EDITABLE_KINDS, TIME_TOKEN, holds_a_time, is_only_a_clock

FIGURE = re.compile(r"\d+(?:[.,:/]\d+)*")
FIGURE_MARK = "#"
FOCUS = ("focus",)
TEXT = "text"
Slot = tuple[object, ...]
Text = tuple[Slot, str]


@dataclass(frozen=True)
class Place:
    words: int
    figures: dict[Slot, tuple[int, ...]] = field(repr=False)
    has_clock: bool = False
    picture: int | None = None      # which of the pictures of the task it looks the same as
    drawing: int = 0                # how many times what is drawn changed until this read, down to the smallest mark

    def moved(self, later: Place) -> set[Slot]:
        """The figures that both reads of one place show with another value, and the texts with one that took others' place."""
        moved = {slot for slot in self.figures.keys() & later.figures.keys() if self.figures[slot] != later.figures[slot]}
        gone, came = _texts_of_only_the_first(self, later), _texts_of_only_the_first(later, self)

        return moved | gone | came if gone and came else moved

    def is_pictured_with(self, other: Place) -> bool:
        """Whether both reads carry a picture to compare."""
        return self.picture is not None and other.picture is not None


def read(snapshot: Snapshot) -> Place:
    """Read a screen whose clocks are calmed as its words and its figures.

    A page names a repeated text once and may lose one that is being redrawn, as a clock or an age is all the time, so
    its texts count as a set, and one that holds a figure is no word of it.
    """
    app = snapshot.app or {}
    shown = [element for element in snapshot.elements if _is_shown(element)]
    texts = [text for text in snapshot.texts if not is_only_a_clock(text) and text.strip(" .") != TIME_TOKEN]
    marks = [((mark.x, mark.y), mark.text) for mark in snapshot.placed]
    words = (app.get("pid"), app.get("bundle_id"), snapshot.dialog, tuple(_describe(element) for element in shown),
             frozenset(text for text in texts if not _holds_a_figure(text)),
             tuple((place, without_figures(text)) for place, text in marks))
    focused = tuple(index for index, element in enumerate(shown) if element.focused)
    figures = _figures([*_element_texts(shown), *(((TEXT,), text) for text in texts), *marks])

    has_clock = any(holds_a_time(text) for text in (*snapshot.texts, *(element.label for element in shown)))

    return Place(hash(words), {**figures, FOCUS: focused}, has_clock)


def operation(action: Action, snapshot: Snapshot | None) -> int:
    """Identify a step by the control it is done on, whatever figures its name shows by then."""
    element = snapshot.get(action.target) if snapshot is not None and action.target is not None else None
    if element is None:
        return hash(action.line())

    name = _name(element)
    alike = [other.id for other in snapshot.elements if _name(other) == name]

    return hash((action.verb, name, alike.index(element.id), action.target2, action.text, action.shape,
                 action.dx, action.dy, action.start, action.end))


def without_figures(text: str) -> str:
    """The words of a text, with one mark in place of each figure."""
    return FIGURE.sub(FIGURE_MARK, text)


def blank_figures(pixels: bytes, snapshot: Snapshot, pictured: Sequence[float]) -> bytes:
    """Leave out of the thumbnail of a pictured frame the controls that name a figure: their text already tells it."""
    blanked = bytearray(pixels)
    for element in snapshot.elements:
        if element.frame and _is_shown(element) and FIGURE.search(element.label):
            _blank(blanked, element.frame, pictured)

    return bytes(blanked)


def _blank(pixels: bytearray, frame: Sequence[float], surface: Sequence[float]) -> None:
    columns, rows = (range(max(0, int((frame[axis] - surface[axis]) * cells / surface[axis + 2])),
                           min(cells, int((frame[axis] + frame[axis + 2] - surface[axis]) * cells / surface[axis + 2]) + 1))
                     for axis, cells in enumerate(THUMBNAIL))
    for row in rows:
        start = row * THUMBNAIL[0]
        pixels[start + columns.start:start + columns.stop] = bytes(len(columns))


def _is_shown(element: Element) -> bool:
    return not (element.offscreen or element.seen or element.kind in ("menu", SURFACE_KIND))


def _name(element: Element) -> tuple[str, str]:
    return element.kind, without_figures(element.label)


def _holds_what_was_set(element: Element) -> bool:
    return is_stateful(element.kind) or element.kind in EDITABLE_KINDS


def _describe(element: Element) -> tuple[object, ...]:
    value = "" if element.secure else str(element.value)
    if not _holds_what_was_set(element):
        value = without_figures(value)

    return *_name(element), value, element.selected, element.enabled, element.marked


def _holds_a_figure(text: str) -> bool:
    return holds_a_time(text) or bool(FIGURE.search(text))


def _texts_of_only_the_first(one: Place, other: Place) -> set[Slot]:
    return {slot for slot in one.figures.keys() - other.figures.keys() if slot[0] == TEXT}


def _is_bare(text: str) -> bool:
    """Whether a text is a figure with no word of its own, such as a date or a count."""
    return bool(FIGURE.search(text)) and not any(character.isalpha() for character in text)


def _element_texts(elements: Iterable[Element]) -> Iterable[Text]:
    for index, element in enumerate(elements):
        yield (element.kind, index), element.label
        if not element.secure and not _holds_what_was_set(element):
            yield (element.kind, index), str(element.value)


def _figures(texts: Iterable[Text]) -> dict[Slot, tuple[int, ...]]:
    """Gather the figures under the words around them, or under their place when there are none."""
    gathered: defaultdict[Slot, list[int]] = defaultdict(list)
    for place, text in texts:
        found = FIGURE.findall(text)
        if found or holds_a_time(text):
            slot = place if _is_bare(text) else (place[0], without_figures(text))
            gathered[slot].extend(hash(figure) for figure in found)

    return {slot: tuple(values) for slot, values in gathered.items()}
