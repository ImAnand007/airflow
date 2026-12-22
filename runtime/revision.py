from __future__ import annotations

import threading
from collections.abc import Iterator
from dataclasses import dataclass, field, replace

from . import livename, redrawn, strictness
from .actions import Action
from .surface import SURFACE_KIND
from .snapshot import Element, Snapshot
from .controlaction import as_meant
from .consent import focus_matches, selection_matches
from .safety import StopFlag
from .startover import told_once

SUPERSEDED = "the request changed after this line was planned: it answers words that are no longer the request"
STALE_READ = "planned on an earlier read of the screen: its element ids were read again since"
NOTHING_CAME = "not done, because the click before it changed nothing on the screen: work out the steps again from here"
NOTHING_DRAWN = "nothing_drawn"      # the reason that has its own account
MOST_EARLIER_READS = 4
DRAFT_CLAUSE = -1      # the key of a plan made while the user speaks: never the index of a clause


@dataclass(frozen=True)
class Ticket:
    number: int
    clause: int | None = None


class Revision:
    def __init__(self, stop: StopFlag | None = None) -> None:
        self._stop = stop
        self._lock = threading.Lock()
        self._number = 0
        self._everything_changed_at = 0
        self._clause_changed_at: dict[int, int] = {}
        self._stop_counted = False

    def ticket(self, clause: int | None = None) -> Ticket:
        """The current revision, for work that answers one clause (or the whole request when None)."""
        with self._lock:
            self._count_stop()
            return Ticket(self._number, clause)

    def change(self, clause: int | None = None) -> None:
        """The words of one clause changed (or of the whole request, when None)."""
        with self._lock:
            self._advance(clause)

    def is_current(self, ticket: Ticket) -> bool:
        """Whether nothing the ticket answers changed since it was given."""
        with self._lock:
            self._count_stop()
            if ticket.clause is None:
                return ticket.number == self._number
            if ticket.number < self._everything_changed_at:
                return False
            return ticket.number >= self._clause_changed_at.get(ticket.clause, 0)

    def _advance(self, clause: int | None) -> None:
        self._number += 1
        if clause is None:
            self._everything_changed_at = self._number
            return

        self._clause_changed_at[clause] = self._number

    def _count_stop(self) -> None:
        """A stop changes the whole request once, and stays counted after the flag is cleared."""
        is_stopped = self._stop is not None and self._stop.is_set()
        if is_stopped and not self._stop_counted:
            self._advance(None)
        self._stop_counted = is_stopped


def names_element(action: Action) -> bool:
    """Whether the line names an element id (#N) of the snapshot it was planned on."""
    return action.target is not None or action.target2 is not None


def is_same_window(planned: Snapshot | None, fresh: Snapshot) -> bool:
    """Whether two reads are the same process, window and document."""
    if planned is None or planned.binding != fresh.binding:
        return False
    if planned.app.get("pid") != fresh.app.get("pid"):
        return False

    return planned.app.get("bundle_id") == fresh.app.get("bundle_id")


def why_stale(reason: str) -> str:
    """What a planner is told of a line that was not done."""
    return NOTHING_CAME if reason == NOTHING_DRAWN else STALE_READ


def is_same_element(planned: Snapshot | None, fresh: Snapshot, action: Action) -> bool:
    """Whether every id the line names still belongs to what it named when the reply was planned."""
    return followed(planned, fresh, action) == action


def followed(planned: Snapshot | None, fresh: Snapshot, action: Action) -> Action | None:
    """The line on the numbers its controls have in a newer read, or None when one is not what was planned."""
    if action.start is not None or planned is None:
        return None

    planned = redrawn.carried(planned, fresh)
    moved = action if strictness.is_strict() else located(action, planned, fresh)

    return moved if _means_the_same(planned, fresh, (action, moved)) else None


def located(action: Action, before: Snapshot, after: Snapshot) -> Action:
    """The action on the numbers its controls have in a newer read, where what came before them may have changed."""
    return replace(action, target=_number_in(action.target, before, after),
                   target2=_number_in(action.target2, before, after))


def _number_in(number: int | None, before: Snapshot, after: Snapshot) -> int | None:
    planned = before.get(number) if number is not None else None
    if planned is None or planned.handle is None and planned.kind != SURFACE_KIND:
        return number

    found = [element.id for element in after.elements if is_same_one(planned, element)]
    return found[0] if len(found) == 1 else number


def _means_the_same(planned: Snapshot, fresh: Snapshot, lines: tuple[Action, Action]) -> bool:
    """Whether a line, as planned and as numbered now, names the same controls of the same window."""
    action, moved = lines
    if not is_same_window(planned, fresh) or not selection_matches(planned, fresh):
        return False
    if action.target is None and not focus_matches(planned, fresh):
        return False

    for number, number_now in ((action.target, moved.target), (action.target2, moved.target2)):
        if number is None:
            continue

        before, after = planned.get(number), fresh.get(number_now)
        if before is None or after is None or not is_same_one(before, after):
            return False

        if action.verb == "press" and (before.selected, before.marked) != (after.selected, after.marked):
            return False

        if before.kind == SURFACE_KIND and action.verb in {"press", "menu", "open", "drag"}:
            return False

    return True


def is_same_one(before: Element, after: Element) -> bool:
    """Whether two reads of an id name one element, not only one with the same kind and name.

    A list of identical controls ("Remove" on every row) gives the same kind and name to many
    elements: the live element (or, for one read from the pixels, its place) tells them apart.
    """
    if (before.role, before.kind) != (after.role, after.kind) or not _is_same_name(before, after):
        return False
    if (before.secure, before.href) != (after.secure, after.href) or before.enabled and not after.enabled:
        return False      # one that was disabled may be what the step before was for: it is the same control, now usable

    if before.handle is not None and after.handle is not None:
        return before.handle == after.handle

    if before.handle is None and after.handle is None:
        return before.frame is not None and before.frame == after.frame

    return False


def _is_same_name(before: Element, after: Element) -> bool:
    """Whether the name is the same, or is a live figure of one element that has not moved."""
    is_in_place = before.handle is not None and before.handle == after.handle and before.frame == after.frame

    return before.label == after.label or is_in_place and livename.is_same_element_name(before, after)


def is_stale(action: Action, bound_generation: int, current_generation: int) -> bool:
    """Whether a line names an element of a screen read that is no longer the current one."""
    return bound_generation != current_generation and names_element(action)


@dataclass
class Reply:
    generation: int
    snapshot: Snapshot | None
    behind: Snapshot | None = None           # the read before a menu opened over it: the planner still names its controls
    earlier: tuple[Snapshot, ...] = ()       # what the turns before this one were planned on, the latest first
    positions_taken: set[int] = field(default_factory=set)
    sent_again: list[Action] = field(default_factory=list)

    def planned(self, action: Action) -> Snapshot | None:
        """The read this line was planned on: the one behind the open menu when only that one has its controls."""
        named = [number for number in (action.target, action.target2) if number is not None]
        is_behind = self.behind is not None and self.snapshot is not None and bool(named)
        if is_behind and all(self.snapshot.get(number) is None for number in named):
            return self.behind

        return self.snapshot

    def once(self, plan: Iterator[Action]) -> Iterator[Action]:
        """The reply's lines, each position once: what a provider sends again is kept aside."""
        for action in told_once(as_meant(line, self.snapshot) for line in plan):
            if action.position is None:
                yield action
                continue

            if action.position in self.positions_taken:
                self.sent_again.append(action)
                continue

            self.positions_taken.add(action.position)
            yield action


def next_reply(earlier: Reply | None, generation: int, snapshot: Snapshot) -> Reply:
    """The reply of a turn planned on this read, which knows what the turns before it were planned on."""
    if earlier is None or earlier.snapshot is None:
        return Reply(generation, snapshot)

    reads = (earlier.snapshot, *earlier.earlier)[:MOST_EARLIER_READS]

    return Reply(generation, snapshot, behind_menu(earlier, snapshot), reads)


def behind_menu(earlier: Reply | None, snapshot: Snapshot) -> Snapshot | None:
    """The last read without the menu that is open on this one."""
    if earlier is None or earlier.snapshot is None or not snapshot.context_menu:
        return None

    return earlier.behind if earlier.snapshot.context_menu else earlier.snapshot
