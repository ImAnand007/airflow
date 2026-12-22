from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence

from ..snapshot import Element
from . import wording
from .limits import ALL_CHARACTERS, FEWEST_CHARACTERS, MOST_CHARACTERS
from .names import shared_name
from .outline import Outline
from .sources import SOURCES, Alike, container

# What holds other things is named by them, and an item of a list is told by its own content.
CONTAINER_KINDS = frozenset({"row", "cell", "table", "outline", "list", "browser", "grid", "column", "icon", "canvas"})
Read = tuple[Element, dict]


def tell_apart(read: Sequence[Read], tree: dict, secure: frozenset[str]) -> None:
    """Give each control that shares its name, or is known only by its place, the words of the item it is in.

    Args:
        read: Each listed control of the window with its node.
        tree: The window's tree.
        secure: The roles whose content is never read.
    """
    controls = [(element, node) for element, node in read if element.kind not in CONTAINER_KINDS]
    groups = [group for group in _alike(controls) if len(group) > 1 or group[0][0].is_unnamed()]
    if not groups:
        return

    outline = Outline(tree, {id(node): element for element, node in controls}, secure)
    told = [pair for group in groups for pair in _items(group, outline)]
    most = _room([element for element, _ in told])
    for element, texts in told:
        element.item = wording.fitted(texts, FEWEST_CHARACTERS if element.offscreen else most)


def _alike(controls: Sequence[Read]) -> list[list[Read]]:
    """The controls of one kind and name, but not the cells of a grid, which say their place."""
    groups: defaultdict[tuple[str, str], list[Read]] = defaultdict(list)
    for element, node in controls:
        if element.place is None or not element.label:
            groups[element.kind, shared_name(element.label)].append((element, node))

    return list(groups.values())


def _items(group: Sequence[Read], outline: Outline) -> list[tuple[Element, list[str]]]:
    """The texts of the item of each control of a group, for those that have any."""
    placed = sorted((position, element) for element, node in group
                    if (position := outline.position(node)) is not None)
    alike = Alike(outline, [position for position, _ in placed], [element.frame for _, element in placed])
    elements = [element for _, element in placed]
    items = _distinct(_worded(alike, shared_name(elements[0].label)))

    return [(element, texts) for element, texts in zip(elements, items, strict=True)
            if texts and not _is_said(texts[0], element.label)]


def _worded(alike: Alike, name: str) -> list[list[str]]:
    """The texts of the first source that has any for each control, or else the names of what is around it."""
    worded: list[list[str]] = [[] for _ in alike.members]
    for source, is_text_needed in (*((source, True) for source in SOURCES), (container, False)):
        words = source(alike)
        found = wording.set_apart([words.get(member, []) for member in alike.members], name, is_text_needed=is_text_needed)
        worded = [texts or more for texts, more in zip(worded, found, strict=True)]
        if all(worded):
            break

    return worded


def _distinct(items: Sequence[Sequence[str]]) -> list[list[str]]:
    """The first words of each item, or what sets two of them apart where they would read the same."""
    shown = [wording.first_words(texts) for texts in items]
    same: defaultdict[str, list[int]] = defaultdict(list)
    for index, texts in enumerate(shown):
        same[wording.fitted(texts, MOST_CHARACTERS)].append(index)

    for indexes in (indexes for indexes in same.values() if len(indexes) > 1):
        for index, texts in zip(indexes, wording.rarest_first([items[index] for index in indexes]), strict=True):
            shown[index] = texts

    return shown


def _is_said(text: str, label: str) -> bool:
    return text.casefold() in label.casefold()


def _room(elements: Sequence[Element]) -> int:
    """How many characters each item in view may take, so that a long list stays short."""
    in_view = sum(not element.offscreen for element in elements)

    return max(FEWEST_CHARACTERS, min(MOST_CHARACTERS, ALL_CHARACTERS // max(1, in_view)))
