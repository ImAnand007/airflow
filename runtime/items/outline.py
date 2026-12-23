from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass

from .. import ax_labels
from ..snapshot import Element
from .names import shared_name

TEXT_ROLE = "AXStaticText"
LINK_KIND = "link"


@dataclass(frozen=True)
class Word:
    position: int
    text: str
    is_name: bool                       # the name of a control, and not a text of the page
    frame: list[float] | None = None
    is_in_view: bool = True


class Outline:
    def __init__(self, tree: dict, controls: Mapping[int, Element], secure: frozenset[str]) -> None:
        """Number the nodes of a tree in reading order, so that a container is a range of numbers.

        Args:
            tree: The window's tree.
            controls: The listed control of a node, by the identity of the node.
            secure: The roles whose content is never read.
        """
        self.words: list[Word] = []
        self._controls = controls
        self._parents: list[int] = []
        self._ends: list[int] = []
        self._positions: dict[int, int] = {}
        self._number(tree, secure)

    def position(self, node: dict) -> int | None:
        """The number of a node, or None when it was not read."""
        return self._positions.get(id(node))

    def inside(self, position: int) -> range:
        """The numbers of a node and of everything inside it."""
        return range(position, self._ends[position])

    def above(self, position: int) -> Iterator[int]:
        """The containers of a node, from the closest one to the window."""
        while (position := self._parents[position]) >= 0:
            yield position

    def children(self, position: int) -> list[range]:
        """What each direct child of a container holds, in order."""
        found, start = [], position + 1
        while start < self._ends[position]:
            found.append(self.inside(start))
            start = self._ends[start]

        return found

    def words_in(self, numbers: range) -> list[Word]:
        """The texts and the names of controls in a part of the tree."""
        return self.words[self._first_word(numbers.start):self._first_word(numbers.stop)]

    def _first_word(self, position: int) -> int:
        return self._words_before[position]

    def _number(self, tree: dict, secure: frozenset[str]) -> None:
        self._words_before = [0]
        waiting: list[tuple[dict, int, bool]] = [(tree, -1, False)]
        while waiting:
            node, parent, is_in_a_control = waiting.pop()
            if not isinstance(node, dict) or node.get("unread"):
                continue

            position = self._place(node, parent)
            is_protected = ax_labels.is_protected(node, secure)
            if not is_protected and not is_in_a_control:
                self._read(node, position)
            self._words_before.append(len(self.words))
            if not is_protected:
                is_control = is_in_a_control or id(node) in self._controls
                waiting += [(child, position, is_control) for child in reversed(node.get("children") or ())]

        self._close()

    def _place(self, node: dict, parent: int) -> int:
        position = len(self._parents)
        self._parents.append(parent)
        self._ends.append(position + 1)
        self._positions[id(node)] = position

        return position

    def _read(self, node: dict, position: int) -> None:
        control = self._controls.get(id(node))
        if control is not None:
            text, is_name = shared_name(control.label), control.kind != LINK_KIND
        elif node.get("role") == TEXT_ROLE:
            text, is_name = ax_labels.plain(node.get("value")) or ax_labels.plain(node.get("title")), False
        else:
            return

        if text:
            self.words.append(Word(position, text, is_name, node.get("frame"), not node.get("offscreen")))

    def _close(self) -> None:
        for position in range(len(self._parents) - 1, 0, -1):
            parent = self._parents[position]
            self._ends[parent] = max(self._ends[parent], self._ends[position])
