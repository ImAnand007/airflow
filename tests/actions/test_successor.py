from __future__ import annotations

import time
from collections.abc import Iterator

import pytest

from runtime import pinning, successor, targetwindow
from runtime import target as command_target
from runtime.actions import Action
from runtime.axtree import Element, Snapshot

from .test_target_real_host import NOTES, pinned, wrapped


@pytest.fixture(autouse=True)
def clean_target() -> Iterator[None]:
    command_target.clear()
    yield
    command_target.clear()


def closing(reader, *, opens_next: bool) -> None:
    """Close the pinned window; the app shows its next one only after it was given time."""
    nodes, errors = reader.ax.ax.nodes, reader.ax.ax.errors
    nodes["app41"].update(AXFocusedWindow=None, AXMainWindow=None)
    del nodes["win"]
    errors["win"] = -25202
    waited = [0.0]

    def pump(seconds: float) -> None:
        waited[0] += seconds
        if opens_next and waited[0] >= 0.3:
            nodes["next"] = {"AXRole": "AXWindow", "AXWindowNumber": 79}
            nodes["app41"].update(AXFocusedWindow="next", AXMainWindow="next")

    reader.pump = pump
    pinning.use_clock(lambda: waited[0])


@pytest.mark.parametrize("opens_next", [True, False])
def test_a_chooser_that_closes_is_followed_into_the_document_it_opens(opens_next: bool):
    reader = wrapped({"app41": {"AXFocusedWindow": "win", "AXMainWindow": "win"},
                      "win": {"AXRole": "AXWindow", "AXWindowNumber": 77}})
    pinned(reader)
    closing(reader, opens_next=opens_next)
    try:
        front = command_target.pinned_front(reader)
    finally:
        pinning.use_clock(time.monotonic)

    assert (front is not None) is opens_next
    assert command_target.window_closed() is not opens_next


@pytest.mark.parametrize(("action", "is_stopped"), [
    (Action("key", text="cmd+w"), False), (Action("tab", text="close"), False), (Action("press", target=1), False),
    (Action("key", text="cmd+n"), True),
])
def test_a_window_the_user_asked_to_close_or_a_stop_waits_for_no_other(action: Action, is_stopped: bool):
    reader = wrapped({"app41": {"AXFocusedWindow": "win", "AXMainWindow": "win"},
                      "win": {"AXRole": "AXWindow", "AXWindowNumber": 77}})
    pinned(reader)
    closing(reader, opens_next=True)
    close = Element(1, "AXButton", "button", "Close", subrole="AXCloseButton")
    successor.expect(action, Snapshot(dict(NOTES), "", [close]), lambda: is_stopped)
    try:
        front = command_target.pinned_front(reader)
        waited = pinning.now()
    finally:
        pinning.use_clock(time.monotonic)

    assert waited == 0.0 and (front is None) is is_stopped


def test_a_command_goes_on_in_the_app_whose_window_it_closed_until_the_user_closes_the_next():
    reader = wrapped({"app41": {"AXFocusedWindow": "win", "AXMainWindow": "win"},
                      "win": {"AXRole": "AXWindow", "AXWindowNumber": 77}})
    pinned(reader)
    closing(reader, opens_next=False)
    successor.expect(Action("press", target=1), None, lambda: False)
    try:
        assert command_target.pinned_front(reader) is not None
        reader.pump(60.0)
        assert command_target.pinned_front(reader) is not None
        assert targetwindow.window_gone_stop(reader, is_app_key=False) is None

        reader.ax.ax.nodes["app41"]["AXFocusedWindow"] = "next"
        reader.ax.ax.nodes["next"] = {"AXRole": "AXWindow", "AXWindowNumber": 79}
        assert command_target.pinned_front(reader) is not None
        reader.ax.ax.nodes["app41"]["AXFocusedWindow"] = None
        assert command_target.pinned_front(reader) is None
    finally:
        pinning.use_clock(time.monotonic)

    assert command_target.window_closed()


def test_a_command_that_began_in_an_app_without_a_window_goes_on_after_the_wait_for_one():
    reader = wrapped({"app41": {}})
    waited = [0.0]
    reader.pump = lambda seconds: waited.__setitem__(0, waited[0] + seconds)
    pinning.use_clock(lambda: waited[0])
    try:
        command_target.pin(reader)
        waited[0] = 60.0

        assert command_target.pinned_front(reader) is not None and not command_target.window_closed()
    finally:
        pinning.use_clock(time.monotonic)

    assert waited == [60.0]

@pytest.mark.parametrize("verb", ["draw", "note", "copy", "answer"])
def test_a_window_the_user_closes_after_a_line_that_touched_nothing_ends_the_command(verb: str):
    reader = wrapped({"app41": {"AXFocusedWindow": "win", "AXMainWindow": "win"},
                      "win": {"AXRole": "AXWindow", "AXWindowNumber": 77}})
    pinned(reader)
    closing(reader, opens_next=False)
    successor.expect(Action(verb, target=1), None, lambda: False)
    try:
        assert command_target.pinned_front(reader) is None
    finally:
        pinning.use_clock(time.monotonic)
