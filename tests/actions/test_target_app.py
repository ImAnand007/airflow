"""The target is the app a command works in: what it does when the app is in front, when another
of its windows is, and when it has no window yet.

Every test uses the real host types through the helpers of `test_target_real_host`.
"""
from __future__ import annotations

import time

import pytest

from runtime import pinning, successor
from runtime import target as command_target
from runtime import targetwindow
from runtime.actions import Action
from runtime.axtree import Element, Snapshot
from runtime.executor import Executor
from runtime.safety import AllowAll

from .test_target_real_host import MUSIC, NOTES, pinned, wrapped


@pytest.fixture(autouse=True)
def clean_target():
    command_target.clear()
    yield
    command_target.clear()


@pytest.fixture(autouse=True)
def enabled(monkeypatch):
    monkeypatch.setattr(command_target, "is_enabled", lambda: True)


def test_a_target_is_behind_when_another_app_is_in_front():
    reader = wrapped({"app41": {"AXFocusedWindow": "win"}, "win": {"AXRole": "AXWindow", "AXWindowNumber": 77}})
    pinned(reader)
    reader._front = dict(MUSIC)

    assert command_target.is_target_behind(reader) is True


def test_a_target_is_not_behind_when_its_app_is_in_front_in_another_window():
    reader = wrapped({"app41": {"AXFocusedWindow": "win"}, "win": {"AXRole": "AXWindow", "AXWindowNumber": 77},
                      "other": {"AXRole": "AXWindow", "AXWindowNumber": 78}})
    pinned(reader)
    reader.ax.ax.nodes["app41"]["AXFocusedWindow"] = "other"

    assert command_target.is_target_behind(reader) is False


def test_a_target_is_not_behind_when_the_app_really_focuses_its_window():
    reader = wrapped({"app41": {"AXFocusedWindow": "win"}, "win": {"AXRole": "AXWindow", "AXWindowNumber": 77}})
    pinned(reader)

    assert command_target.is_target_behind(reader) is False


def test_a_window_that_closed_while_the_app_has_another_is_followed():
    reader = wrapped({"app41": {"AXFocusedWindow": "win", "AXMainWindow": "win"},
                      "win": {"AXRole": "AXWindow", "AXWindowNumber": 77}})
    pinned(reader)
    reader.ax.ax.nodes["app41"]["AXFocusedWindow"] = "other"
    reader.ax.ax.nodes["app41"]["AXMainWindow"] = "other"
    reader.ax.ax.nodes["other"] = {"AXRole": "AXWindow", "AXWindowNumber": 78}
    del reader.ax.ax.nodes["win"]
    reader.ax.ax.errors["win"] = -25202      # invalid element: the window is gone, which a busy one is not

    assert command_target.current().is_alive(reader) is True
    assert targetwindow.refresh_window(reader, NOTES["pid"]) == "other"
    assert command_target.current().window == "other" and not command_target.window_closed()


def test_a_window_the_app_does_not_name_now_is_the_remembered_one():
    reader = wrapped({"app41": {"AXFocusedWindow": "win", "AXMainWindow": "win"},
                      "win": {"AXRole": "AXWindow", "AXWindowNumber": 77}})
    pinned(reader)
    for name in ("AXFocusedWindow", "AXMainWindow"):
        del reader.ax.ax.nodes["app41"][name]

    assert targetwindow.refresh_window(reader, NOTES["pid"]) == "win"


def test_the_read_follows_the_window_the_app_focuses_now():
    reader = wrapped({"app41": {"AXFocusedWindow": "win", "AXMainWindow": "win"},
                      "win": {"AXRole": "AXWindow", "AXWindowNumber": 77},
                      "other": {"AXRole": "AXWindow", "AXWindowNumber": 78}})
    pinned(reader)
    backend = reader.ax

    assert backend.attr_raw(backend.app_element(NOTES["pid"]), "AXFocusedWindow") == "win"

    reader.ax.ax.nodes["app41"]["AXFocusedWindow"] = "other"
    reader.ax.ax.nodes["app41"]["AXMainWindow"] = "other"

    assert backend.attr_raw(backend.app_element(NOTES["pid"]), "AXFocusedWindow") == "other"
    assert command_target.current().window == "other" and command_target.current().window_number == 78


def test_the_picture_identity_follows_the_window_the_app_focuses_now():
    reader = wrapped({"app41": {"AXFocusedWindow": "win", "AXMainWindow": "win"},
                      "win": {"AXRole": "AXWindow", "AXWindowNumber": 77},
                      "other": {"AXRole": "AXWindow", "AXWindowNumber": 78}})
    pinned(reader)

    reader.ax.ax.nodes["app41"]["AXFocusedWindow"] = "other"
    reader.ax.ax.nodes["app41"]["AXMainWindow"] = "other"

    window, number = targetwindow.window_now(reader, NOTES["pid"])

    assert window == "other" and number == 78


def test_a_sheet_the_app_focuses_resolves_to_its_window():
    reader = wrapped({"app41": {"AXFocusedWindow": "sheet"},
                      "sheet": {"AXRole": "AXSheet", "AXParent": "win"},
                      "win": {"AXRole": "AXWindow", "AXWindowNumber": 77}})

    window, number = targetwindow.window_of(reader, NOTES["pid"])

    assert window == "win" and number == 77


def test_an_app_with_no_window_stays_the_target_without_waiting_for_one():
    reader = wrapped({"app51": {}}, front=MUSIC, running=[MUSIC])
    started = time.monotonic()

    pinned_app = command_target.pin(reader)

    assert pinned_app is not None and pinned_app.pid == MUSIC["pid"] and pinned_app.window is None
    assert time.monotonic() - started < 1.0
    assert pinned_app.is_alive(reader) is True


def test_an_app_opened_with_no_window_is_bound_by_path_without_waiting_for_one():
    reader = wrapped({"app51": {}}, front=MUSIC, running=[MUSIC])
    started = time.monotonic()

    pinned_app = command_target.pin(reader, app_path=MUSIC["path"])

    assert pinned_app is not None and pinned_app.pid == MUSIC["pid"] and pinned_app.window is None
    assert time.monotonic() - started < 1.0


def test_a_windowless_target_is_looked_up_again_when_its_grace_ends():
    ticks = [0.0]
    pinning.use_clock(lambda: ticks[0])
    try:
        reader = wrapped({"app51": {}}, front=MUSIC, running=[MUSIC])
        pinned_app = command_target.pin(reader)
        assert pinned_app.window is None

        reader.ax.ax.nodes["app51"]["AXFocusedWindow"] = "win"
        reader.ax.ax.nodes["win"] = {"AXRole": "AXWindow", "AXWindowNumber": 77}
        ticks[0] = 100.0

        assert pinned_app.is_alive(reader) is True
    finally:
        pinning.use_clock(time.monotonic)


def test_a_display_name_that_differs_from_the_bundle_name_still_matches():
    reader = wrapped(front={"name": "Musica", "bundle_id": "com.apple.Music", "pid": 51,
                            "path": "/System/Applications/Music.app"})
    executor = Executor(reader, AllowAll())

    assert executor.wait_front("/System/Applications/Music.app", timeout=0.0) is True


def test_an_app_already_in_front_is_not_waited_for():
    reader = wrapped(front={"name": "Musica", "bundle_id": "com.apple.Music", "pid": 51,
                            "path": "/System/Applications/Music.app"}, running=[MUSIC])
    started = time.monotonic()

    assert Executor(reader, AllowAll()).wait_front("/System/Applications/Music.app", timeout=5.0) is True

    assert time.monotonic() - started < 1.0


def test_a_key_goes_to_the_session_stream_when_the_target_app_is_in_front():
    reader = wrapped({"app41": {"AXFocusedWindow": "win"}, "win": {"AXRole": "AXWindow", "AXWindowNumber": 77}})
    pinned(reader)

    assert Executor(reader, AllowAll())._key_process() is None


def test_a_key_goes_to_the_target_process_when_its_app_is_behind():
    reader = wrapped({"app41": {"AXFocusedWindow": "win"}, "win": {"AXRole": "AXWindow", "AXWindowNumber": 77}})
    pinned(reader)
    reader._front = dict(MUSIC)

    assert Executor(reader, AllowAll())._key_process() == NOTES["pid"]


def test_a_key_is_refused_when_a_browser_bubble_took_the_keyboard():
    reader = wrapped({"app41": {"AXFocusedWindow": "bubble", "AXMainWindow": "main"},
                      "bubble": {"AXRole": "AXWindow", "AXSubrole": "AXUnknown"},
                      "main": {"AXRole": "AXWindow", "AXSubrole": "AXStandardWindow", "AXWindowNumber": 3}})
    reader.app_by_pid = lambda pid: {"bundle_id": "com.google.Chrome", "pid": pid}
    pinned(reader, number=3)

    assert targetwindow.key_window_changed(reader, Snapshot(app=dict(NOTES))) is True


def test_a_replacement_the_app_lists_only_in_ax_windows_is_followed():
    reader = wrapped({"app41": {"AXFocusedWindow": "win", "AXMainWindow": "win", "AXWindows": ["win"]},
                      "win": {"AXRole": "AXWindow", "AXWindowNumber": 77},
                      "other": {"AXRole": "AXWindow", "AXWindowNumber": 78}})
    pinned(reader)

    for name in ("AXFocusedWindow", "AXMainWindow"):
        del reader.ax.ax.nodes["app41"][name]
    reader.ax.ax.nodes["app41"]["AXWindows"] = ["other"]
    del reader.ax.ax.nodes["win"]
    reader.ax.ax.errors["win"] = -25202

    assert targetwindow.refresh_window(reader, NOTES["pid"]) == "other"
    assert command_target.current().window == "other"


def test_a_delivery_keeps_the_window_the_command_was_verified_on():
    reader = wrapped({"app41": {"AXFocusedWindow": "win", "AXMainWindow": "win"},
                      "win": {"AXRole": "AXWindow", "AXWindowNumber": 77},
                      "other": {"AXRole": "AXWindow", "AXWindowNumber": 78}})
    pinned(reader)
    reader.ax.ax.nodes["app41"]["AXFocusedWindow"] = "other"
    reader.ax.ax.nodes["app41"]["AXMainWindow"] = "other"

    assert targetwindow.pinned_window(reader, NOTES["pid"]) == "win"
    assert targetwindow.refresh_window(reader, NOTES["pid"]) == "other"


def test_a_delivery_stops_when_the_window_it_was_verified_on_is_gone():
    reader = wrapped({"app41": {"AXFocusedWindow": "win", "AXMainWindow": "win"},
                      "win": {"AXRole": "AXWindow", "AXWindowNumber": 77},
                      "other": {"AXRole": "AXWindow", "AXWindowNumber": 78}})
    pinned(reader)
    reader.ax.ax.nodes["app41"]["AXFocusedWindow"] = "other"
    reader.ax.ax.nodes["app41"]["AXMainWindow"] = "other"
    del reader.ax.ax.nodes["win"]
    reader.ax.ax.errors["win"] = -25202

    assert targetwindow.pinned_window(reader, NOTES["pid"]) is None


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
    finally:
        pinning.use_clock(time.monotonic)
        successor.expect(Action("wait"), None, lambda: False)

    assert front is None and command_target.window_closed()
