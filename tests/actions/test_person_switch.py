from __future__ import annotations

from collections.abc import Iterator

import pytest

from runtime import keys
from runtime import target as command_target
from runtime.actions import Action
from runtime.host import events
from runtime.safety import StopFlag
from runtime.takeover import TakeoverWatcher
from tests.safety.test_takeover import FakeEvent, FakeQuartz

from .test_target_real_host import MUSIC, NOTES, ScreenReader, pinned, wrapped

PLAYER = {**MUSIC, "regular": True}
HOLD_KEY = 61


@pytest.fixture(autouse=True)
def quartz(keyboard_guard) -> Iterator[FakeQuartz]:
    fake = FakeQuartz()
    fake.kCGKeyboardEventKeycode = 9
    events.use_keyboard(fake)
    command_target.clear()
    try:
        yield fake
    finally:
        command_target.clear()
        events.use_keyboard(keyboard_guard)


@pytest.fixture
def reader() -> ScreenReader:
    reader = wrapped({"app41": {"AXFocusedWindow": "win", "AXMainWindow": "win"},
                      "win": {"AXRole": "AXWindow", "AXWindowNumber": 77},
                      "app51": {"AXFocusedWindow": "other", "AXMainWindow": "other"},
                      "other": {"AXRole": "AXWindow", "AXWindowNumber": 78}})
    pinned(reader)
    command_target.expect(Action("press", target=1), None, reader, lambda: False)
    return reader


@pytest.fixture
def watcher() -> TakeoverWatcher:
    return TakeoverWatcher(StopFlag())


def pid_once_the_player_is_in_front(reader: ScreenReader) -> int:
    reader.actual_front = lambda: dict(PLAYER)
    return command_target.pinned_front(reader)["pid"]


@pytest.mark.parametrize("kind", ["mouse", "key"])
def test_the_app_the_person_goes_to_right_after_an_action_is_not_followed(
        reader: ScreenReader, watcher: TakeoverWatcher, kind: str) -> None:
    watcher._on_event(kind, FakeEvent())

    assert pid_once_the_player_is_in_front(reader) == NOTES["pid"]
    assert not watcher.stop.is_set()


def test_the_app_an_action_opens_is_followed_past_the_events_of_the_action(
        reader: ScreenReader, watcher: TakeoverWatcher, quartz: FakeQuartz) -> None:
    own_click = FakeEvent()
    own_click.fields[quartz.kCGEventSourceUserData] = keys.MAGIC
    watcher._on_event("mouse", own_click)

    assert pid_once_the_player_is_in_front(reader) == PLAYER["pid"]


@pytest.mark.parametrize("kind", ["move", "scroll"])
def test_the_app_an_action_opens_is_followed_while_a_hand_rests_on_the_mouse(
        reader: ScreenReader, watcher: TakeoverWatcher, kind: str) -> None:
    watcher._on_event(kind, FakeEvent())

    assert pid_once_the_player_is_in_front(reader) == PLAYER["pid"]


def test_the_app_an_action_opens_is_followed_while_the_key_to_talk_is_held(
        reader: ScreenReader, watcher: TakeoverWatcher, quartz: FakeQuartz) -> None:
    watcher.ignore_keycodes = {HOLD_KEY}
    held = FakeEvent()
    held.fields[quartz.kCGKeyboardEventKeycode] = HOLD_KEY
    watcher._on_event("key", held)

    assert pid_once_the_player_is_in_front(reader) == PLAYER["pid"]
