from __future__ import annotations

import pytest

from runtime.result import DONE, FAILED
from runtime.window_action import move_window

SCREEN = (0.0, 25.0, 1440.0, 875.0)
START = (0.0, 0.0, 900.0, 600.0)
UNREADABLE = "the window or its screen could not be read"
BAD_FRAMES = [
    None,
    (),
    (0.0,),
    (0.0, 0.0, 900.0),
    (0.0, 0.0, 900.0, 600.0, 1.0),
    (0.0, 0.0, 0.0, 600.0),
    (0.0, 0.0, 900.0, -600.0),
    (float("nan"), 0.0, 900.0, 600.0),
    (0.0, float("inf"), 900.0, 600.0),
    ("0", 0.0, 900.0, 600.0),
    (None, 0.0, 900.0, 600.0),
    (True, 0.0, 900.0, 600.0),
]


class FakeController:
    def __init__(self, frames, visible=SCREEN, accepts=True):
        self.frames = list(frames)
        self.visible, self.accepts, self.moves = visible, accepts, []

    def front_window(self):
        return "window"

    def frame(self, window):
        if len(self.frames) > 1:
            return self.frames.pop(0)
        return self.frames[0]

    def visible_frame(self, window):
        return self.visible

    def move(self, window, placement, original):
        self.moves.append(placement)
        return self.accepts


def run(controller, direction="full"):
    return move_window(controller, direction, lambda: False)


@pytest.mark.parametrize("bad_frame", BAD_FRAMES)
def test_invalid_window_frames_fail_before_moving(bad_frame):
    controller = FakeController([bad_frame])

    outcome = run(controller)

    assert outcome.status == FAILED
    assert outcome.detail == UNREADABLE
    assert controller.moves == []


@pytest.mark.parametrize("bad_frame", BAD_FRAMES)
def test_invalid_screen_frames_fail_before_moving(bad_frame):
    controller = FakeController([START], visible=bad_frame)

    outcome = run(controller)

    assert outcome.status == FAILED
    assert outcome.detail == UNREADABLE
    assert controller.moves == []


def test_negative_window_and_screen_coordinates_are_accepted():
    original = (-1500.0, -200.0, 800.0, 600.0)
    visible = (-1920.0, 25.0, 1920.0, 1055.0)
    controller = FakeController([original, (-1920.0, 25.0, 960.0, 1055.0)], visible=visible)

    outcome = run(controller, "left")

    assert outcome.status == DONE
    assert len(controller.moves) == 1


def test_nonfinite_target_fails_before_moving():
    controller = FakeController([(10.0, 10.0, 100.0, 100.0)], visible=(1.7e308, 0.0, 1.7e308, 100.0))

    outcome = run(controller, "right")

    assert outcome.status == FAILED
    assert outcome.detail == UNREADABLE
    assert controller.moves == []


@pytest.mark.parametrize("bad_frame", [
    None,
    (),
    (0.0,),
    (0.0, 0.0, 900.0),
    (float("nan"), 0.0, 900.0, 600.0),
    ("0", 0.0, 900.0, 600.0),
])
def test_invalid_frame_after_move_fails_and_restores(bad_frame):
    controller = FakeController([START, bad_frame, START])

    outcome = run(controller)

    assert outcome.status == FAILED
    assert "put back" in outcome.detail
    assert len(controller.moves) == 2
    assert controller.moves[1].as_frame() == list(START)


@pytest.mark.parametrize("bad_frame", [
    None,
    (float("nan"), 0.0, 900.0, 600.0),
    (0.0, 0.0, 900.0, -1.0),
])
def test_invalid_frames_after_restore_are_not_formatted(bad_frame):
    controller = FakeController([START, bad_frame, bad_frame])

    outcome = run(controller)

    assert outcome.status == FAILED
    assert outcome.detail == "the system clamped the window: it is left at an unknown place"
