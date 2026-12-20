from __future__ import annotations

from dataclasses import replace

import pytest

from runtime import lang
from runtime.binding import Binding
from runtime.fast import Router
from runtime.live import LiveCommand, LiveReport
from runtime.result import FAILED, REFUSED, STOPPED
from runtime.snapshot import Element, Snapshot
from tests.planning.test_longtask import BoardSession, Selector
from tests.support.live_fakes import FakeExecutor, FakeReader

REQUEST = "Scroll to the end of the list"
APP = {"name": "Example", "bundle_id": "org.example.app", "pid": 27}


class Reader(FakeReader):
    def front(self) -> dict:
        return APP

    def pump(self, seconds: float) -> None:
        return None


class ListSession(BoardSession):
    length = 20
    change = ""
    change_at = 1

    def __init__(self) -> None:
        super().__init__(Selector('open_app "Unexpected"'))
        self.reader = Reader()
        self.ex = FakeExecutor()

    def _read_front(self, heard: object) -> Snapshot:
        step = len(self.ex.ran)
        number = min(step, self.length)
        row = Element(1, "AXRow", "row", f"Item {number}", handle=number)
        snapshot = Snapshot(APP, elements=[row], binding=Binding("main"))
        if step != self.change_at:
            return snapshot

        if self.change == "stop":
            self.ex.stop.set()
        if self.change == "revision":
            self.revision.change()

        return {
            "private": replace(snapshot, binding=Binding("main", page="page", url="https://mail.google.com")),
            "window": replace(snapshot, binding=Binding("second")),
            "page": replace(snapshot, binding=Binding("main", page="tab", url="https://example.org")),
            "dialog": replace(snapshot, dialog="sheet"),
            "app": replace(snapshot, app={**APP, "pid": 17}),
            "missing": replace(snapshot, binding=None),
            "hidden": replace(snapshot, elements=[replace(row, offscreen=True)]),
            "secure": replace(snapshot, elements=[replace(row, secure=True)]),
            "empty": replace(snapshot, elements=[]),
        }.get(self.change, snapshot)


def run(session: ListSession, text: str = REQUEST, code: str = "en") -> LiveReport:
    """Exercise final routing, session planning and action dispatch with a simulated desktop."""
    router = Router(apps_index=lambda: {}, apps_resolve=lambda *args, **kwargs: None, is_folder=lambda path: False)
    command = LiveCommand(session, session.ex, router=router, log=lambda *_: None, decide=lambda note: None)
    try:
        return command.finish(text, code)
    finally:
        command.close()


@pytest.mark.parametrize("code", lang.available())
def test_local_list_navigation_reaches_the_end_without_a_model(code: str) -> None:
    terms = lang.document(code)["list_navigation"]
    text = terms["actions"][0] + " " + terms["destinations"][0]
    session = ListSession()
    result = run(session, text, code)

    assert not result.error and not result.cloud_calls and not result.brain_calls
    assert session.ex.ran == ["scroll down"] * 22


@pytest.mark.parametrize(("code", "text"), [
    ("en", "scroll down until you see Item 19 in the list"),
    ("es", "bajá hasta que veas Item 19 en la lista"),
    ("fi", "vieritä alas kunnes Item 19 näkyy listassa"),
])
def test_a_row_goal_finishes_as_soon_as_the_requested_row_appears(code: str, text: str) -> None:
    session = ListSession()
    result = run(session, text, code)

    assert not result.error and session.ex.ran == ["scroll down"] * 19


@pytest.mark.parametrize("text", [
    "open a document then scroll until you see Item 19 in the list",
    "press until the counter reaches 19",
    "play until you reach the end of the list",
    "delete until you see Item 19 in the list",
])
def test_local_traversal_never_infers_previous_steps_or_other_operations(text: str) -> None:
    session = ListSession()
    assert run(session, text).error
    assert not session.ex.ran


@pytest.mark.parametrize("change", ["window", "page", "app", "dialog", "empty", "missing", "secure", "hidden", "stop", "revision"])
def test_losing_the_bound_readable_list_stops_instead_of_scrolling_again(change: str) -> None:
    session = ListSession()
    session.change = change
    assert run(session).error
    assert session.ex.ran == ["scroll down"]


@pytest.mark.parametrize("change", ["empty", "missing", "secure", "dialog", "hidden", "private"])
def test_require_a_readable_list_before_the_first_action(change: str) -> None:
    session = ListSession()
    session.change = change
    session.change_at = 0
    assert run(session).error
    assert not session.ex.ran


@pytest.mark.parametrize("status", [FAILED, REFUSED, STOPPED])
def test_do_not_retry_a_failed_or_cancelled_scroll(status: str) -> None:
    session = ListSession()
    session.ex.statuses["scroll down"] = status
    result = run(session)
    assert session.ex.ran == ["scroll down"]
    assert result.error or result.refused


def test_rows_that_never_move_cannot_prove_the_end_of_a_list() -> None:
    session = ListSession()
    session.length = 0
    assert run(session).error
    assert session.ex.ran == ["scroll down"] * 2


def test_a_list_traversal_is_not_replayed_as_a_fixed_number_of_scrolls() -> None:
    session = ListSession()
    router = Router(apps_index=lambda: {}, apps_resolve=lambda *args, **kwargs: None, is_folder=lambda path: False)
    command = LiveCommand(session, session.ex, router=router, log=lambda *_: None, decide=lambda note: None)
    try:
        assert not command.finish(REQUEST, "en").error
        assert command.last_run is None or not command.last_run.clean
    finally:
        command.close()


def test_an_explicit_step_limit_applies_even_when_new_rows_keep_appearing() -> None:
    session = ListSession()
    session.max_steps = 8
    assert run(session).error
    assert session.ex.ran == ["scroll down"] * 8


def test_already_visible_row_requires_no_action() -> None:
    session = ListSession()
    result = run(session, "scroll until you see Item 0 in the list")
    assert not result.error and not result.brain_calls and not session.ex.ran


def test_a_missing_row_stops_at_the_verified_end_of_the_list() -> None:
    session = ListSession()
    assert run(session, "scroll until you see Item 999 in the list").error
    assert session.ex.ran == ["scroll down"] * 22


def test_do_not_accept_a_target_that_first_appears_in_a_different_window() -> None:
    session = ListSession()
    session.change = "window"
    assert run(session, "scroll until you see Item 1 in the list").error
    assert session.ex.ran == ["scroll down"]


def test_a_dry_run_never_starts_a_traversal() -> None:
    session = ListSession()
    session.ex.dry_run = True
    assert run(session).error
    assert not session.ex.ran


def test_a_superseded_request_cannot_claim_a_row_found_during_the_last_read() -> None:
    session = ListSession()
    session.change = "revision"

    report = run(session, "scroll until you see Item 1 in the list")

    assert report.error and session.ex.ran == ["scroll down"]
