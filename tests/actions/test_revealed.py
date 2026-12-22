from __future__ import annotations

from dataclasses import replace

import pytest

from runtime.actions import Action, parse
from runtime.chainfollow import ChainState, follow_chain
from runtime.executor import DONE, Result
from runtime.lookidentity import WINDOW_ROLE
from runtime.revision import Reply, next_reply
from runtime.session_types import Report
from runtime.snapshot import Element, Snapshot
from runtime.surface import SURFACE_KIND
from tests.actions.test_chainselection import APP, PAGE
from tests.actions.test_closingmenu import Host
from tests.moving.fakes import picture_of, scene

WINDOW = Element(9, WINDOW_ROLE, SURFACE_KIND, "the whole window", frame=[0.0, 0.0, 1324.0, 868.0])
SHIPPED = Element(1, "AXButton", "button", "Shipped", frame=[40.0, 200.0, 80.0, 30.0], handle="shipped", in_web=True)
CLOSE = Element(1, "AXButton", "button", "Close dialog", frame=[900.0, 100.0, 80.0, 30.0], handle="close", in_web=True)
DIALOG = Snapshot(APP, "Shipments", [CLOSE, WINDOW], binding=PAGE)


def _page(control: Element = SHIPPED, **fields: object) -> Snapshot:
    return Snapshot(APP, "Shipments", [replace(control, **fields)], binding=PAGE)


def _after_closing(shown: Snapshot, *, before: Snapshot | None, planned: Snapshot = DIALOG) -> Action | None:
    """What the click on the page behind a dialog becomes after the line that closed it."""
    lines = iter(parse("press #1\npress #9 60 210"))
    first = Reply(0, before) if before is not None else None
    host = Host(0)
    host._read_front = lambda heard: shown
    state = ChainState(action=next(lines), plan=lines, progress=None, picture=replace(picture_of(scene(), 1.0), element_id=9),
                       pictures=None, snapshot=planned, reply=next_reply(first, 1, planned), heard=None, pressed=None, ran=1,
                       chain_limit=12, is_browser=True, result=Result(DONE, "press"), report=Report("en", "open it"),
                       history=[], cloud=True, started=0.0)

    return follow_chain(host, state).action


def test_a_click_on_the_page_behind_a_dialog_goes_on_to_its_control_once_the_dialog_is_closed() -> None:
    after = _page(id=3, handle="drawn again")

    action = _after_closing(after, before=_page())

    assert action is not None and action.line() == "press #3"


@pytest.mark.parametrize(("shown", "before"), [
    (_page(), None),
    (_page(), _page(label="Voided")),
    (_page(), _page(frame=[40.0, 260.0, 80.0, 30.0])),
    (_page(label="Delete"), _page(label="Delete")),
    (_page(frame=[400.0, 200.0, 80.0, 30.0]), _page()),
])
def test_a_click_behind_a_dialog_is_dropped_when_what_is_there_is_not_known_or_has_a_risk(
        shown: Snapshot, before: Snapshot | None) -> None:
    assert _after_closing(shown, before=before) is None


def test_a_click_on_a_control_of_the_dialog_itself_does_not_fall_on_the_page() -> None:
    planned = replace(DIALOG, elements=[CLOSE, replace(SHIPPED, id=2, label="Save"), WINDOW])

    assert _after_closing(_page(), before=_page(), planned=planned) is None


def test_only_the_last_reads_are_kept_for_a_reply() -> None:
    reply = None
    for number in range(8):
        reply = next_reply(reply, number, _page(id=number + 1))

    assert [read.elements[0].id for read in reply.earlier] == [7, 6, 5, 4]
