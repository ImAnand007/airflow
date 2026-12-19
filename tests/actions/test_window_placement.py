from __future__ import annotations

from runtime.result import DONE, FAILED, STOPPED
from runtime.safety import StopFlag
from runtime.window_action import move_window
from runtime.windows import Placement

SINGLE = (0.0, 25.0, 1440.0, 875.0)


class RecordingWindows:
    def __init__(self, clamps_to: tuple[float, float, float, float] | None = None,
                 stop: StopFlag | None = None) -> None:
        self.current = [0.0, 0.0, 900.0, 600.0]
        self.visible = SINGLE
        self.clamps_to = clamps_to
        self.stop = stop
        self.calls: list[str] = []
        self.moves = 0

    def front_window(self) -> object | None:
        self.calls.append("front_window")
        return "win"

    def frame(self, window: object) -> tuple[float, float, float, float] | None:
        self.calls.append("frame")
        return tuple(self.current)

    def visible_frame(self, window: object) -> tuple[float, float, float, float] | None:
        self.calls.append("visible_frame")
        if self.stop is not None:
            self.stop.set()
        return self.visible

    def move(self, window: object, placement: Placement, original: tuple[float, float, float, float]) -> bool:
        self.calls.append("move")
        self.moves += 1
        if self.clamps_to is not None and self.moves == 1:
            self.current = list(self.clamps_to)
            return True
        self.current = placement.as_frame()
        return True


def test_a_window_move_reads_places_and_verifies_the_frame_in_order() -> None:
    windows = RecordingWindows()

    outcome = move_window(windows, "left", lambda: False)

    assert outcome.status == DONE
    assert windows.calls == ["front_window", "frame", "visible_frame", "move", "frame"]


def test_a_stop_before_the_move_leaves_the_window_untouched() -> None:
    stop = StopFlag()
    windows = RecordingWindows(stop=stop)

    outcome = move_window(windows, "left", stop.is_set)

    assert outcome.status == STOPPED
    assert windows.calls == ["front_window", "frame", "visible_frame"]


def test_a_clamped_window_is_restored_before_it_is_read_again() -> None:
    windows = RecordingWindows(clamps_to=(0.0, 25.0, 700.0, 875.0))

    outcome = move_window(windows, "full", lambda: False)

    assert outcome.status == FAILED and "put back" in outcome.detail
    assert windows.calls == ["front_window", "frame", "visible_frame", "move", "frame", "move", "frame"]
