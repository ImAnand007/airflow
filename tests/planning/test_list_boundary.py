import pytest

from runtime.longtask import AutomaticTurns
from runtime.progress.tracker import UNVERIFIED
from runtime.rows import ListTraversal, RowChange
from runtime.snapshot import Element, Snapshot

from .test_longtask import BoardSession, Planner

REQUEST = "Scroll down until the end of the list"


class ListSession(BoardSession):
    def __init__(self, changes: int, last: str = "scroll down") -> None:
        super().__init__(Planner(["scroll down"] * (changes + 1) + [last]))
        self.changes = changes

    def _read_front(self, heard: object) -> Snapshot:
        screen = super()._read_front(heard)
        offset = min(len(self.ex.ran), self.changes)
        screen.texts.clear()
        screen.elements.append(Element(20, "AXRow", "row", f"Record {offset}"))
        return screen


def test_passive_reads_cannot_replace_either_forward_scroll() -> None:
    traversal = ListTraversal()
    traversal.observe(["Alpha"])
    traversal.observe(["Beta"], forward_scroll=True)
    traversal.observe(["Beta"])
    assert traversal.observe(["Beta"], forward_scroll=True) == RowChange.SAME
    assert traversal.observe(["Beta"], forward_scroll=True) == RowChange.ENDED


@pytest.mark.parametrize("changes", [2, 3, 16, 38])
def test_the_last_forward_scroll_can_verify_a_long_traversal(changes: int) -> None:
    session = ListSession(changes)
    report = session.handle(REQUEST, "en", max_rounds=AutomaticTurns(3))
    assert report.finished and not report.error
    assert session.ex.ran == ["scroll down"] * (changes + 2)


@pytest.mark.parametrize("last", ["press #1", "scroll up", "done", "long\npress #1", "wait"])
def test_the_verification_turn_cannot_run_unrelated_actions(last: str) -> None:
    session = ListSession(4, last)
    report = session.handle(REQUEST, "en", max_rounds=AutomaticTurns(3))
    assert not report.finished and report.error == UNVERIFIED
    assert session.ex.ran == ["scroll down"] * 5


@pytest.mark.parametrize(("changes", "turns", "actions"), [(0, AutomaticTurns(1), 1), (2, 3, 3),
                                                            (39, AutomaticTurns(3), 40)])
def test_no_extension_for_stationary_lists_explicit_limits_or_hard_caps(
    changes: int, turns: int | AutomaticTurns, actions: int,
) -> None:
    session = ListSession(changes)
    report = session.handle(REQUEST, "en", max_rounds=turns)
    assert not report.finished and report.error
    assert len(session.ex.ran) == actions
