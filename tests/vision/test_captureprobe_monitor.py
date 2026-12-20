"""The capture self-test runs at most once per interval, from a fake clock and host."""
from __future__ import annotations

from PIL import Image

from runtime import captureprobe

FRAME = [0.0, 0.0, 60.0, 60.0]


class FakePixels:
    def available(self) -> bool:
        return True

    def window_of(self, pid: int) -> tuple[int, list[float]]:
        return 1, list(FRAME)

    def grab(self, pid: int) -> tuple[object, list[float]]:
        return content(), FRAME

    def pointer_picture(self, image: object, frame: list[float], size: tuple[int, int]) -> object:
        return image


def content() -> Image.Image:
    picture = Image.new("RGB", (60, 60), (255, 255, 255))
    picture.paste((10, 20, 30), (0, 0, 30, 30))
    return picture


def front() -> dict[str, int]:
    return {"pid": 7}


def test_the_first_check_always_runs() -> None:
    monitor = captureprobe.Monitor(FakePixels(), front)
    monitor.clock = lambda: 1000.0

    checked = monitor.check()

    assert checked is not None and checked.is_ok


def test_a_second_check_before_the_interval_is_skipped() -> None:
    now = [1000.0]
    monitor = captureprobe.Monitor(FakePixels(), front)
    monitor.clock = lambda: now[0]

    monitor.check()
    now[0] += 30.0

    assert monitor.check() is None


def test_a_check_after_the_interval_runs_again() -> None:
    now = [1000.0]
    monitor = captureprobe.Monitor(FakePixels(), front)
    monitor.clock = lambda: now[0]

    monitor.check()
    now[0] += captureprobe.DEFAULT_REPROBE_INTERVAL_IN_SECONDS

    assert monitor.check() is not None


def test_a_forced_check_ignores_the_interval() -> None:
    now = [1000.0]
    monitor = captureprobe.Monitor(FakePixels(), front)
    monitor.clock = lambda: now[0]

    monitor.check()
    now[0] += 1.0

    assert monitor.check(force=True) is not None


def test_due_is_true_before_any_check() -> None:
    monitor = captureprobe.Monitor(FakePixels(), front)
    monitor.clock = lambda: 5.0

    assert monitor.due()


def test_the_monitor_reads_the_front_app_on_every_check() -> None:
    calls: list[int] = []

    def read_front() -> dict[str, int]:
        calls.append(1)
        return {"pid": 7}

    monitor = captureprobe.Monitor(FakePixels(), read_front)
    monitor.clock = lambda: 1000.0

    monitor.check()

    assert len(calls) == 1
