from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace

import pytest

from runtime.actions import Action, parse
from runtime.binding import Binding
from runtime.chainfollow import ChainState, follow_chain
from runtime.executor import DONE, Result
from runtime.revision import Reply
from runtime.safety import StopFlag
from runtime.session_types import Report
from runtime.snapshot import Element, Snapshot

APP = {"name": "Browser", "bundle_id": "org.example.browser", "pid": 3}
PAGE = Binding("window", (0,), "page", "https://board.example.org/")


class Hands:
    dry_run = False

    def __init__(self) -> None:
        self.stop = StopFlag()


class Reader:
    def pump(self, seconds: float) -> None:
        """Pass no time."""


class Host:
    chain_settle_s = 0.0
    generation = 0

    def __init__(self, fresh: Snapshot) -> None:
        self.reader, self.ex, self.fresh = Reader(), Hands(), fresh

    def monotonic(self) -> float:
        return 0.0

    def _settled(self, snap: Snapshot, heard: object, read_back: bool = False) -> Snapshot:
        return self.fresh

    def _once_it_answers(self, snap: Snapshot, pressed: object, next_one: object = None) -> Snapshot:
        return snap

    def _read_front(self, heard: object) -> Snapshot:
        return self.fresh

    def _verify_completion(self, *args: object) -> bool:
        return False


def grid(*selected: int, kind: str = "cell") -> Snapshot:
    cells = [Element(number, "AXCell", kind, f"Place {number}", handle=f"place {number}", in_web=True,
                     selected=number in selected) for number in range(1, 5)]

    return Snapshot(APP, "Board", [*cells, Element(5, "AXButton", "button", "Apply", handle="apply")], binding=PAGE)


def follows(planned: Snapshot, fresh: Snapshot, first: str, second: str) -> bool:
    lines: Iterator[Action] = iter(parse(f"{first}\n{second}"))
    action = next(lines)
    state = ChainState(action=action, plan=lines, progress=None, picture=None, pictures=None, snapshot=planned,
                       reply=Reply(0, planned), heard=None, pressed=None, ran=1, chain_limit=12,
                       result=Result(DONE, first), report=Report("en", "move it"), history=[], cloud=True, started=0.0)

    return follow_chain(Host(fresh), state).action is not None


@pytest.mark.parametrize("planned", [grid(), grid(3)])
@pytest.mark.parametrize("second", ["press #2", "press #5"])
def test_a_press_follows_the_press_that_selected_a_place(planned: Snapshot, second: str) -> None:
    assert follows(planned, grid(1), "press #1", second)


@pytest.mark.parametrize(("fresh", "first", "second"), [
    (grid(3), "press #1", "press #2"),
    (grid(1, 3), "press #1", "press #2"),
    (grid(2), "press #1", "press #2"),
    (grid(1), "press #1", "press #1"),
    (grid(1), "press #5", "press #2"),
    (grid(1), "focus #1", "press #2"),
    (replace(grid(1), binding=Binding("other")), "press #1", "press #2"),
])
def test_another_selection_still_ends_the_reply(fresh: Snapshot, first: str, second: str) -> None:
    assert not follows(grid(), fresh, first, second)


def drawn_again(snapshot: Snapshot, **changes: object) -> Snapshot:
    """The same page after it built its grid again: every place is new to the system."""
    return replace(snapshot, elements=[replace(element, handle=f"{element.handle} again", **changes)
                                       if element.kind == "cell" else element for element in snapshot.elements])


def placed(snapshot: Snapshot) -> Snapshot:
    return replace(snapshot, elements=[replace(element, frame=[0.0, 20.0 * element.id, 80.0, 20.0])
                                       for element in snapshot.elements])


@pytest.mark.parametrize("second", ['type #1 "250"', "press #2", "press #5"])
def test_a_line_goes_on_in_a_grid_that_the_press_drew_again(second: str) -> None:
    assert follows(placed(grid()), drawn_again(placed(grid(1))), "press #1", second)


def test_a_text_follows_the_press_on_its_own_place() -> None:
    assert follows(grid(), grid(1), "press #1", 'type #1 "250"')


@pytest.mark.parametrize("fresh", [
    drawn_again(placed(grid(1)), label="Remove"), drawn_again(placed(grid(1)), frame=[9.0, 9.0, 80.0, 20.0]),
    drawn_again(grid(1))])
def test_a_control_that_cannot_be_told_from_another_is_not_taken_for_the_one_before(fresh: Snapshot) -> None:
    assert not follows(placed(grid()), fresh, "press #1", "press #2")


def test_equal_names_in_a_list_that_moved_up_are_not_taken_for_the_same_control() -> None:
    planned = placed(replace(grid(), elements=[replace(element, label="Remove") if element.kind == "cell" else element
                                               for element in grid().elements]))

    assert not follows(planned, drawn_again(planned), "press #5", "press #2")
