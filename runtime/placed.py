from __future__ import annotations

import unicodedata
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass

from vendor.opendive.mac import tree as T

from . import ax_labels

HEADER = "short texts and tiles of the page, each at its place by the rulers (a gap in x is an empty place):"
TEXT_ROLE = "AXStaticText"
WINDOW_ROLE = "AXWindow"
TILE_ROLES = frozenset({"AXImage", "AXGroup"})
NAMED_ROLES = frozenset({"AXLink", "AXHeading"})       # their text is a name the planner already reads
SHORT_CHARACTERS = 2
NUMBER_CHARACTERS = 6
TILE_LABEL_CHARACTERS = 40
TILE_SIDES = (12.0, 160.0)
TILES_OF_ONE_SIZE = 4
FEWEST_MARKS, MOST_MARKS = 2, 100


@dataclass(frozen=True)
class Mark:
    text: str
    x: int
    y: int
    height: int


def marks(tree: dict, secure: frozenset[str]) -> tuple[Mark, ...]:
    """The short texts and named tiles a page draws, each at its place, in reading order.

    The list of visible texts names a repeated text once and says no place, which loses a board or
    a grid. Places count points from the top-left corner of the window, as the rulers of its
    picture do.

    Args:
        tree: The window's tree.
        secure: The roles whose content is never read.

    Returns:
        Every mark, repeated ones included, or nothing when the page draws fewer than two.
    """
    window = tree.get("frame")
    if tree.get("role") != WINDOW_ROLE or not T.has_area(window):
        return ()

    nodes = [node for node, _, _, content in ax_labels.with_regions(tree, secure) if content and node.get("in_web")]
    tiles = _tiles(nodes)
    named = {id(child) for tile in tiles for child, *_ in ax_labels.with_regions(tile, secure)}
    found = [_mark(tile, ax_labels.label(tile), window) for tile in tiles]
    found += [_mark(text, _text(text), window) for node in nodes if id(node) not in named
              for text in _short_texts(node)]
    if len(found) < FEWEST_MARKS:
        return ()

    return tuple(mark for row in _rows(found) for mark in row)[:MOST_MARKS]


def mark_lines(found: tuple[Mark, ...], quote: Callable[[str], str]) -> Iterator[str]:
    """What the marks are and one line for each row of them, every one quoted and with its place."""
    if found:
        yield HEADER
    for row in _rows(found):
        shown = " | ".join(f'"{quote(mark.text)}" x {mark.x}' for mark in row)
        yield f"at y {min(mark.y for mark in row)}: {shown}"


def _tiles(nodes: list[dict]) -> list[dict]:
    named = [node for node in nodes if node.get("role") in TILE_ROLES and _is_tile(node)]
    sizes = Counter(_size(node) for node in named)

    return [node for node in named if sizes[_size(node)] >= TILES_OF_ONE_SIZE]


def _is_tile(node: dict) -> bool:
    if not T.has_area(node.get("frame")) or not 0 < len(ax_labels.label(node)) <= TILE_LABEL_CHARACTERS:
        return False

    smallest, largest = TILE_SIDES
    return all(smallest <= side <= largest for side in node["frame"][2:])


def _size(node: dict) -> tuple[int, int]:
    return round(node["frame"][2]), round(node["frame"][3])


def _short_texts(node: dict) -> list[dict]:
    """The texts of a plain container, when none of them is part of a sentence."""
    if node.get("role") in NAMED_ROLES:
        return []

    texts = [child for child in node.get("children") or () if child.get("role") == TEXT_ROLE and _text(child)]
    if not all(_is_short(_text(text)) for text in texts):
        return []

    return [text for text in texts if T.has_area(text.get("frame")) and not text.get("offscreen")]


def _text(node: dict) -> str:
    return ax_labels.plain(node.get("value")) or ax_labels.plain(node.get("title"))


def _is_short(text: str) -> bool:
    if text.isdecimal():
        return len(text) <= NUMBER_CHARACTERS

    return len(text) <= SHORT_CHARACTERS and any(_is_drawn(character) for character in text)


def _is_drawn(character: str) -> bool:
    return character.isalnum() or unicodedata.category(character) == "So"


def _mark(node: dict, text: str, window: list) -> Mark:
    left, top, width, height = node["frame"]

    return Mark(text, round(left + width / 2 - window[0]), round(top + height / 2 - window[1]), round(height))


def _rows(found: list[Mark] | tuple[Mark, ...]) -> list[list[Mark]]:
    rows: list[list[Mark]] = []
    for mark in sorted(found, key=lambda mark: (mark.y, mark.x)):
        if rows and mark.y - rows[-1][0].y <= min(mark.height, rows[-1][0].height) / 2:
            rows[-1].append(mark)
        else:
            rows.append([mark])

    return [sorted(row, key=lambda mark: mark.x) for row in rows]
