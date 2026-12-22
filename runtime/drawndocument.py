from __future__ import annotations

from functools import lru_cache

from . import cellbox
from .lang import available, fold
from .relevance.tokens import words
from .risklabels import writes_a_document
from .snapshot import Element, Snapshot
from .surface import SURFACE_KIND
from .world.phrasing import listed_in


def is_drawn_document(snapshot: Snapshot) -> bool:
    """Whether the keys go to a document of a page whose words are in its picture and not in the read.

    Such a page keeps one named text area that only takes the keys. A message or a comment box is as empty, but the page
    around it has no undo and redo of its own. A sheet does, and what holds its keys has no name.
    """
    elements = snapshot.elements
    is_idle = not any(element.focused for element in elements)
    area = next((element for element in elements if (element.focused or is_idle) and _only_takes_keys(element)), None)
    if area is None or not writes_a_document(area, elements):
        return False

    return is_an_editor(snapshot) and not cellbox.is_in_a_sheet(snapshot)


def is_drawn_work(snapshot: Snapshot) -> bool:
    """Whether an editor of a page only draws what is made in it, so the names in its window are those of the tools."""
    is_a_surface = any(element.kind == SURFACE_KIND and not element.seen and element.in_web for element in snapshot.elements)

    return is_an_editor(snapshot) and (is_a_surface or cellbox.is_in_a_sheet(snapshot) or is_drawn_document(snapshot))


def is_all_text(snapshot: Snapshot) -> bool:
    """Whether the page has no other text area. One that has, such as the notes of a slide, holds its words in boxes."""
    return sum(element.kind == "textarea" and element.in_web for element in snapshot.elements) == 1


def is_an_editor(snapshot: Snapshot) -> bool:
    """Whether a page offers its own undo and redo, which only a page where something is made has."""
    first_words = {word for element in snapshot.elements if element.in_web for word in words(element.label)[:1]}

    return not any(first_words.isdisjoint(_history_words(name)) for name in ("undo", "redo"))


def shows_a_word(field: Element) -> bool:
    """Whether a field holds more than the invisible characters a page keeps in the one that only takes its keys."""
    return any(character.isprintable() and not character.isspace() for character in field.value)


def _only_takes_keys(element: Element) -> bool:
    is_named_area = element.kind == "textarea" and element.in_web and bool(element.label)

    return is_named_area and not element.secure and not shows_a_word(element)


@lru_cache(maxsize=2)
def _history_words(name: str) -> frozenset[str]:
    """How a tool that takes back or repeats a step is called in every language: a page may not speak the user's."""
    return frozenset(fold(str(word)) for code in available() for word in listed_in(code, "history_tools", name))
