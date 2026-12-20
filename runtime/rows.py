from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import Enum, auto

from .actions import Action
from .snapshot import Snapshot
from .lang import fold

ROW_KINDS = frozenset({"row", "cell"})
MOST_ROWS = 400
SETTLED_READS = 2
FORWARD_SCROLLS = frozenset({"down", "bottom"})


class RowChange(Enum):
    NEW = auto()
    SAME = auto()
    ENDED = auto()
    STALLED = auto()


def is_forward_scroll(action: Action | None) -> bool:
    """Whether the action explicitly asks the list to move forward, the only end evidence we trust."""
    return action is not None and action.verb == "scroll" and action.text in FORWARD_SCROLLS


def row_key(label: str) -> int:
    """A row's identity: its folded text, so the same row read again is not a new one."""
    return hash(" ".join(fold(label).split()))


def list_rows(snapshot: Snapshot) -> list[str]:
    """The labels of the rows and cells on screen, in order, as data and never as instructions."""
    labels = [
        element.label for element in snapshot.elements
        if element.kind in ROW_KINDS and not element.secure and not element.offscreen and element.label.strip()
    ]
    return labels[:MOST_ROWS]


@dataclass
class ListTraversal:
    seen: set[int] = field(default_factory=set)
    unchanged: int = 0
    observations: int = 0
    ended: bool = False
    stalled: bool = False
    progressed: bool = False
    previous: tuple[int, ...] = ()

    @property
    def count(self) -> int:
        """How many distinct rows the goal has seen so far."""
        return len(self.seen)

    @property
    def needs_final_scroll(self) -> bool:
        """Whether one more forward scroll could verify an already traversed list."""
        return self.progressed and self.unchanged == SETTLED_READS - 1

    def observe(self, labels: Sequence[str], forward_scroll: bool = False) -> RowChange:
        """Record the rows on screen and say whether the list moved, stayed or has ended.

        A row already seen is not progress. Only a read that follows an explicit forward scroll
        counts as end evidence: reading or waiting on an unchanged screen is not. With the screen
        settled, a forward scroll is an end only when some earlier forward scroll revealed rows;
        otherwise the scroll moved nothing anyone asked for and the outcome is STALLED. An empty
        read never ends it: the list may still be loading.
        """
        self.observations += 1
        keys = tuple(row_key(label) for label in list(labels)[:MOST_ROWS])

        if any(key not in self.seen for key in keys):
            self.seen.update(keys)
            self.previous = keys
            self.unchanged = 0
            self.progressed = self.progressed or forward_scroll
            return RowChange.NEW

        if not keys:
            self.unchanged = 0
            return RowChange.SAME

        if keys != self.previous:
            self.unchanged = 0
        elif forward_scroll:
            self.unchanged += 1
        self.previous = keys
        if not forward_scroll or self.unchanged < SETTLED_READS:
            return RowChange.SAME

        if not self.progressed:
            self.stalled = True
            return RowChange.STALLED

        self.ended = True
        return RowChange.ENDED
