from __future__ import annotations

from runtime.frames.schema import Thumbnail
from runtime.perception import View
from runtime.perception.watch import Pacing, Watch

WIDTH = HEIGHT = 8
FRAME = (0.0, 0.0, 8.0, 8.0)
BASELINE = 10
BELOW = 21
CHANGED = 240


def make_view(value: int = BASELINE) -> View:
    pixels = bytearray([BASELINE]) * (WIDTH * HEIGHT)
    if value != BASELINE:
        pixels[0] = value
    return View(5, FRAME, Thumbnail(bytes(pixels), (WIDTH, HEIGHT), 1.0, "signature", 0.0))


def test_visual_change_callback_fires_once_on_the_first_meaningful_change() -> None:
    changes: list[int] = []
    watch = Watch(make_view(), make_view, lambda: False, on_visual_change=lambda: changes.append(1))

    assert watch._record(make_view(BELOW)) is True
    assert changes == []

    assert watch._record(make_view(CHANGED)) is True
    assert changes == [1]

    assert watch._record(make_view(CHANGED)) is True
    assert changes == [1]


def test_visual_change_callback_does_not_turn_a_lost_capture_into_a_success() -> None:
    changes: list[int] = []
    watch = Watch(make_view(), make_view, lambda: False, on_visual_change=lambda: changes.append(1))

    assert watch._record(None) is False

    assert watch.is_lost()
    assert changes == [1]


def test_a_failing_visual_change_callback_never_breaks_the_watch() -> None:
    def broken() -> None:
        raise RuntimeError("observer failed")

    watch = Watch(make_view(), make_view, lambda: False, on_visual_change=broken)

    assert watch._record(make_view(CHANGED)) is True
    assert watch.has_changed()
    assert not watch.is_lost()


def test_visual_watch_keeps_five_fps_and_final_region_checks() -> None:
    target = (0.0, 0.0, 4.0, 4.0)
    views = [make_view(BASELINE), make_view(CHANGED), make_view(CHANGED)]
    watch = Watch(make_view(), lambda: views.pop(0), lambda: False, on_visual_change=lambda: None)

    assert watch.is_current((target,))
    assert not watch.is_current((target,))
    assert watch.has_changed()
    assert not watch.is_lost()
    assert watch.is_current(())


def test_visual_callback_takes_no_frame_argument() -> None:
    seen: list[str] = []
    watch = Watch(make_view(), make_view, lambda: False, on_visual_change=lambda: seen.append("changed"))

    watch._record(make_view(CHANGED))

    assert seen == ["changed"]


def test_a_watch_tells_whether_the_window_drew_something_since_it_was_last_asked() -> None:
    views = [make_view(CHANGED), make_view(CHANGED), *[make_view(BASELINE)] * 9]
    watch = Watch(make_view(), lambda: views.pop(0), lambda: False, Pacing(clock=Ticks(), wait=lambda wake, seconds: False))

    assert watch.is_current(()) and watch.take_moved()
    assert watch.is_current(()) and not watch.take_moved()
    assert watch.moves_soon()
    assert not watch.moves_soon()


class Ticks:
    now = 0.0

    def __call__(self) -> float:
        self.now += 0.1
        return self.now
