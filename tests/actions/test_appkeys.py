"""A key with no element is addressed to the target app, not to the window it had.

Every test reads the real host types through `test_target_real_host.wrapped`: a container walks as
a non-list, a frame comes back opaque, and a failed read leaves its AX error behind.
"""
from __future__ import annotations

import time

import pytest

from runtime import binding, pinning
from runtime import target as command_target
from runtime.actions import parse_line
from runtime.axtree import Element, Snapshot
from runtime.executor import DONE, FAILED, STOPPED, Executor
from runtime.safety import AllowAll
from tests.support.savefakes import Clock

from .test_target_real_host import MUSIC, wrapped


APP = {"name": "Editor", "bundle_id": "com.apple.Editor", "pid": 71, "path": "/Applications/Editor.app"}
WINDOW_NODES = {"app71": {"AXFocusedWindow": "win", "AXMainWindow": "win"},
                "win": {"AXRole": "AXWindow", "AXWindowNumber": 77}}
GONE = -25202


class Quiet(Executor):
    """An executor whose keys never reach the system: it records what it would type and press."""

    def __init__(self, reader) -> None:
        super().__init__(reader, AllowAll())
        self.pressed: list[str] = []
        self.typed: list[str] = []

    def _press(self, combo: str) -> bool:
        self.pressed.append(combo)
        return True

    def _type_text(self, text: str) -> bool:
        self.typed.append(text)
        return True


def app_with_a_way_to_reopen_in_front() -> object:
    reader = wrapped(WINDOW_NODES, front=APP, running=[APP])
    command_target.pin_window(reader)

    return reader


def close_its_window(reader) -> None:
    """Close the pinned window; the wait for the app's next one runs on a clock only the pump moves."""
    clock = Clock()
    reader.pump = clock.sleep
    pinning.use_clock(clock.now)
    del reader.ax.ax.nodes["win"]
    reader.ax.ax.errors["win"] = GONE


def app_that_names_no_window_after_its_window_closed() -> object:
    reader = app_with_a_way_to_reopen_in_front()
    close_its_window(reader)
    reader.ax.ax.nodes["app71"] = {"AXFocusedWindow": None, "AXMainWindow": None}

    return reader


def reader_that_loses_the_front(after_calls: int) -> object:
    """The app answers as the one in front for `after_calls` asks and another app is in front after
    that: the moment its window is gone but it has not yet left the keyboard."""
    reader = app_with_a_way_to_reopen_in_front()
    close_its_window(reader)
    assert command_target.pinned_front(reader) is None       # the read that notices the closure

    class LosesTheFront:
        ax = reader.ax

        def __init__(self) -> None:
            self.calls = 0

        def actual_front(self) -> dict:
            self.calls += 1
            return dict(APP if self.calls <= after_calls else MUSIC)

        def front(self) -> dict:
            return command_target.pinned_front(self) or self.actual_front()

        def running_apps(self) -> list:
            return reader.running_apps()

        def pump(self, seconds: float) -> None:
            reader.pump(seconds)

    return LosesTheFront()


def windowless(kind: str = "sheet", window: str = "Untitled", texts=(), elements=()) -> Snapshot:
    return Snapshot(app=dict(APP), window=window, dialog=kind, texts=list(texts),
                    elements=list(elements), scope=kind)


def button(identifier: int = 1, label: str = "Cancelar", **attributes) -> Element:
    return Element(id=identifier, role="AXButton", kind="button", label=label, handle="b", **attributes)


@pytest.fixture(autouse=True)
def clean_target():
    command_target.clear()
    yield
    command_target.clear()
    pinning.use_clock(time.monotonic)


def test_a_key_with_no_element_still_goes_to_the_app_in_front_after_its_window_closed():
    reader = app_with_a_way_to_reopen_in_front()
    close_its_window(reader)
    keys = Quiet(reader)

    result = keys.run(parse_line("key cmd+n"), windowless("", ""), "en")

    assert result.status == DONE and keys.pressed == ["cmd+n"]
    assert not command_target.window_closed()


def test_a_key_still_goes_to_the_app_after_a_read_unpinned_it():
    reader = app_with_a_way_to_reopen_in_front()
    close_its_window(reader)

    assert command_target.pinned_front(reader) is None      # a read unpins the app with no window
    assert command_target.window_closed() and command_target.current() is None
    keys = Quiet(reader)

    result = keys.run(parse_line("key cmd+n"), windowless("", ""), "en")

    assert result.status == DONE and keys.pressed == ["cmd+n"]
    assert not command_target.window_closed()


def test_an_element_line_refused_first_does_not_stop_the_next_key():
    reader = app_with_a_way_to_reopen_in_front()
    close_its_window(reader)

    assert command_target.pinned_front(reader) is None
    keys = Quiet(reader)

    refused = keys.run(parse_line("press #1"), windowless("", "", elements=[button()]), "en")
    result = keys.run(parse_line("key cmd+n"), windowless("", ""), "en")

    assert refused.status == FAILED and refused.detail == command_target.WINDOW_CLOSED
    assert result.status == DONE and keys.pressed == ["cmd+n"]


def test_a_key_with_no_element_is_refused_when_the_app_is_behind_after_its_window_closed():
    reader = wrapped({**WINDOW_NODES, "app51": {}}, front=MUSIC, running=[APP, MUSIC])
    command_target.pin_window(reader, app_path=APP["path"])
    close_its_window(reader)
    keys = Quiet(reader)

    result = keys.run(parse_line("key cmd+n"), windowless("", ""), "en")

    assert result.status == FAILED and result.detail == command_target.WINDOW_CLOSED
    assert keys.pressed == [] and command_target.window_closed()


def test_a_line_that_names_an_element_of_the_closed_window_is_still_refused():
    reader = app_with_a_way_to_reopen_in_front()
    close_its_window(reader)
    keys = Quiet(reader)

    result = keys.run(parse_line("press #1"), windowless("", "", elements=[button()]), "en")

    assert result.status == FAILED and result.detail == command_target.WINDOW_CLOSED


def test_a_key_is_not_pressed_when_the_app_leaves_the_front_before_dispatch():
    reader = reader_that_loses_the_front(after_calls=2)
    keys = Quiet(reader)

    result = keys.run(parse_line("key cmd+n"), None, "en")

    assert result.status == FAILED and result.detail == command_target.WINDOW_CLOSED
    assert keys.pressed == [] and command_target.window_closed()


def test_a_key_planned_on_the_window_that_closed_still_reaches_the_app():
    reader = app_that_names_no_window_after_its_window_closed()
    assert command_target.pinned_front(reader) is None       # a read notices the closure
    keys = Quiet(reader)
    planned = Snapshot(app=dict(APP), window="Untitled", binding=binding.Binding("win"))

    result = keys.run(parse_line("key cmd+n"), planned, "en")

    assert result.status == DONE and keys.pressed == ["cmd+n"]


def test_an_element_line_is_refused_again_after_the_recovery_key_unpinned_by_a_read():
    reader = app_with_a_way_to_reopen_in_front()
    close_its_window(reader)

    assert command_target.pinned_front(reader) is None
    keys = Quiet(reader)

    result = keys.run(parse_line("key cmd+n"), windowless("", ""), "en")

    assert result.status == DONE and not command_target.window_closed()
    refused = keys.run(parse_line("press #1"), windowless("", "", elements=[button()]), "en")

    assert not refused.ok and keys.pressed == ["cmd+n"]


class StopsWhilePressing(Quiet):
    """An executor the user stops while its key is being sent: the press never lands."""

    def _press(self, combo: str) -> bool:
        self.stop.set()
        return False


def test_a_key_cancelled_while_pressing_keeps_the_app_the_command_is_about():
    reader = app_with_a_way_to_reopen_in_front()
    close_its_window(reader)

    assert command_target.pinned_front(reader) is None
    keys = StopsWhilePressing(reader)

    result = keys.run(parse_line("key cmd+n"), windowless("", ""), "en")

    assert result.status == STOPPED
    assert command_target.window_closed() and command_target.current() is None


def test_the_app_whose_window_closed_is_kept_when_the_closure_is_noticed_twice():
    reader = app_with_a_way_to_reopen_in_front()
    close_its_window(reader)

    assert command_target.pinned_front(reader) is None       # a read unpins and records the app
    command_target.mark_closed()                             # another caller notices the same closure

    assert command_target.closed_app() is not None and command_target.closed_app().pid == APP["pid"]
