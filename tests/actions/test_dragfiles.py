"""The drag of a file: the element decides the guard, whatever app shows it."""
import pytest

from runtime.actions import parse_line
from runtime.executor import DONE, FAILED, STALE, Executor
from runtime.safety import AllowAll
from tests.actions.drag_fakes import FakeReader, FileAX, Gesture, element, live, snap_in_another_app


@pytest.fixture
def gesture(monkeypatch) -> Gesture:
    monkeypatch.setattr("runtime.executor.time.sleep", lambda s: None)
    return Gesture()


def test_a_drag_of_a_file_is_verified_in_any_app_that_shows_it(gesture):
    """The file an element stands for decides the guard, not the app that shows it."""
    a = element(1, "nota.txt", handle="h1")
    b = element(2, "Carpeta", frame=(300.0, 200.0, 60.0, 40.0), handle="h2")
    ax = FileAX(live(a, b), addresses={"h1": "file:///Users/ana/nota.txt"})
    ex = Executor(FakeReader(ax=ax), AllowAll(), input_device=gesture)

    r = ex.run(parse_line("drag #1 #2"), snap_in_another_app(a, b), "es")

    assert r.status == STALE and "could not be verified" in r.detail
    assert gesture.drags == []


def test_a_drag_of_a_file_that_is_verified_at_both_ends_is_dispatched(gesture):
    a = element(1, "nota.txt", handle="h1")
    b = element(2, "Carpeta", frame=(300.0, 200.0, 60.0, 40.0), handle="h2")
    ax = FileAX(live(a, b), addresses={"h1": "file:///Users/ana/nota.txt"}, hits={120: "h1", 330: "h2"})
    ex = Executor(FakeReader(ax=ax), AllowAll(), input_device=gesture)

    r = ex.run(parse_line("drag #1 #2"), snap_in_another_app(a, b), "es")

    assert r.status == DONE
    assert gesture.drags == [(120.0, 110.0, 330.0, 220.0)]


def test_a_row_whose_host_answers_no_address_is_not_a_file(gesture):
    """A list of notes is not a list of files: only the address an element carries decides."""
    a = element(1, "nota.txt", handle="h1", role="AXRow", kind="row")
    b = element(2, "Carpeta", frame=(300.0, 200.0, 60.0, 40.0), handle="h2", role="AXRow", kind="row")
    ex = Executor(FakeReader(ax=FileAX(live(a, b))), AllowAll(), input_device=gesture)

    r = ex.run(parse_line("drag #1 #2"), snap_in_another_app(a, b), "es")

    assert r.status == DONE
    assert gesture.drags == [(120.0, 110.0, 330.0, 220.0)]


def test_an_offset_drag_of_a_file_with_no_named_destination_is_refused(gesture):
    a = element(1, "nota.txt", handle="h1")
    ax = FileAX(live(a), addresses={"h1": "file:///Users/ana/nota.txt"})
    ex = Executor(FakeReader(ax=ax), AllowAll(), input_device=gesture)

    r = ex.run(parse_line("drag #1 120 -30"), snap_in_another_app(a), "es")

    assert r.status == FAILED and "named destination" in r.detail
    assert gesture.drags == []
