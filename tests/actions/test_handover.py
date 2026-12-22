from __future__ import annotations

import time
from collections.abc import Iterator

import pytest

from runtime import handover, pinning
from runtime import target as command_target
from runtime.actions import Action
from runtime.liveapps import AX_INVALID_ELEMENT

from .test_target_real_host import MUSIC, NOTES, pinned, wrapped

PLAYER = {**MUSIC, "regular": True}


@pytest.fixture(autouse=True)
def clock() -> Iterator[list[float]]:
    now = [100.0]
    pinning.use_clock(lambda: now[0])
    command_target.clear()
    yield now
    command_target.clear()
    pinning.use_clock(time.monotonic)


@pytest.fixture
def reader():
    reader = wrapped({"app41": {"AXFocusedWindow": "win", "AXMainWindow": "win"},
                      "win": {"AXRole": "AXWindow", "AXWindowNumber": 77},
                      "app51": {"AXFocusedWindow": "other", "AXMainWindow": "other"},
                      "other": {"AXRole": "AXWindow", "AXWindowNumber": 78}})
    pinned(reader)
    return reader


def comes_forward(reader, app: dict) -> None:
    reader.actual_front = lambda: dict(app)


def is_gone(reader, *handles: str) -> None:
    for handle in handles:
        reader.ax.ax.nodes.pop(handle)
        reader.ax.ax.errors[handle] = AX_INVALID_ELEMENT


def acted(reader, action: Action) -> None:
    command_target.expect(action, None, reader, lambda: False)


def front_pid(reader) -> int:
    return command_target.pinned_front(reader)["pid"]


def test_the_app_a_press_opens_is_the_one_worked_in_next(reader) -> None:
    acted(reader, Action("press", target=1))
    comes_forward(reader, PLAYER)
    acted(reader, Action("wait"))

    assert front_pid(reader) == PLAYER["pid"]
    assert command_target.current().window_number == 78


def test_an_app_that_comes_forward_long_after_the_action_is_not_followed(reader, clock: list[float]) -> None:
    acted(reader, Action("press", target=1))
    comes_forward(reader, PLAYER)
    clock[0] += handover.LONGEST_OPENING_IN_SECONDS + 0.1

    assert front_pid(reader) == NOTES["pid"]


def test_a_helper_with_no_windows_of_its_own_is_not_followed(reader) -> None:
    acted(reader, Action("press", target=1))
    comes_forward(reader, {**PLAYER, "regular": False})

    assert front_pid(reader) == NOTES["pid"]


def test_the_app_the_person_works_in_is_not_followed(reader) -> None:
    comes_forward(reader, PLAYER)
    acted(reader, Action("press", target=1))

    assert front_pid(reader) == NOTES["pid"]


def test_the_action_of_a_command_that_ended_opens_nothing_for_the_next(reader) -> None:
    acted(reader, Action("press", target=1))
    pinned(reader)
    comes_forward(reader, PLAYER)

    assert front_pid(reader) == NOTES["pid"]


@pytest.mark.parametrize("keys", ["cmd+w", "cmd+q"])
def test_the_app_uncovered_by_a_closing_key_is_not_followed(reader, keys: str) -> None:
    acted(reader, Action("key", text=keys))
    is_gone(reader, "win")
    comes_forward(reader, PLAYER)

    assert command_target.pinned_front(reader) is None
    assert command_target.window_closed()


def test_the_app_uncovered_by_one_that_exited_is_not_followed(reader) -> None:
    acted(reader, Action("press", target=1))
    is_gone(reader, "app41", "win")
    comes_forward(reader, PLAYER)

    assert command_target.pinned_front(reader) is None
    assert command_target.window_closed()
