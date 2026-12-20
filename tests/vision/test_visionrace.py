from __future__ import annotations

import threading
from collections.abc import Callable, Sequence
from threading import Barrier, Event, Thread

import pytest
from PIL import Image

from runtime import look, pipeline
from runtime.axtree import Element, Snapshot
from runtime.fast import config
from runtime.picturebudget import PictureBudget
from runtime.picturescreen import PictureScreen
from tests.support.vision_capture import BOARD, WINDOW, WINDOW_NUMBER, PictureReader, WindowPixels

APP = {"name": "Chrome", "bundle_id": "com.google.Chrome", "pid": 7}
TIMEOUT_IN_SECONDS = 2.0
PREPARE_THREAD_PREFIX = "picture-prepare"


@pytest.fixture(autouse=True)
def strict_looking(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pin the shipped privacy gates on: what this file checks is what they refuse."""
    monkeypatch.setitem(config(), "look", {"enabled": True, "always": True, "strict": True})


def new_image() -> Image.Image:
    return Image.new("RGB", (1600, 1200), "white")


def bare_window() -> Snapshot:
    return Snapshot(app=APP.copy(), window="Board", binding=BOARD, elements=[
        Element(1, "AXButton", "button", "Draw", frame=[10.0, 10.0, 30.0, 30.0], handle="button"),
    ])


def live_prepare_workers() -> list[threading.Thread]:
    return [thread for thread in threading.enumerate() if thread.name.startswith(PREPARE_THREAD_PREFIX)]


class WindowNumberPixels(WindowPixels):
    def __init__(self, image: object, window_number: int = WINDOW_NUMBER) -> None:
        super().__init__(APP["pid"], image, WINDOW.copy())
        self.window_number = window_number

    def window_of(self, pid: int) -> tuple[int, list[float]] | None:
        if pid != self.pid:
            return None

        return self.window_number, self.frame.copy()


class PairedPixels(WindowNumberPixels):
    def __init__(self, image: object, barrier: Barrier, error: Exception | None = None,
                 on_verified: Callable[[], None] | None = None) -> None:
        super().__init__(image)
        self.barrier = barrier
        self.error = error
        self.on_verified = on_verified
        self.overlapped = False
        self.levels: list[str] = []

    def read_text(self, image: object, languages: Sequence[str] | None = None, min_confidence: float = 0.4,
                  max_words_per_line: int = 8, level: str = "ui") -> list[tuple[str, list[float]]]:
        assert image is self.image

        self.reads += 1
        self.levels.append(level)
        if self.reads == 1:
            self.barrier.wait(timeout=TIMEOUT_IN_SECONDS)
            self.overlapped = True

            if self.on_verified is not None:
                self.on_verified()

        if self.error is not None:
            raise self.error

        return [("Draw", [0.1, 0.1, 0.2, 0.1])]


class PairedPrepare:
    def __init__(self, barrier: Barrier, on_prepared: Callable[[], None] | None = None) -> None:
        self.barrier = barrier
        self.on_prepared = on_prepared
        self.calls = 0
        self.overlapped = False
        self.picture: look.Picture | None = None

    def __call__(self, whole: object, window_frame: list[float], shown: Element, started: float) -> look.Picture:
        self.calls += 1
        self.barrier.wait(timeout=TIMEOUT_IN_SECONDS)
        self.overlapped = True

        if self.on_prepared is not None:
            self.on_prepared()

        self.picture = look.Picture("data:image/jpeg;base64,prepared", shown.id, 600, 400, 1.0)
        return self.picture


class FailingGrabPixels(WindowPixels):
    def grab_window(self, window_number: int) -> object:
        self.grabs += 1
        raise RuntimeError("capture failed")


def make_request(snapshot: Snapshot, pixels: WindowPixels,
                 prepare: Callable[[object, list[float], Element, float], look.Picture] | None = None
                 ) -> look.PictureRequest:
    screen = PictureScreen(PictureReader(snapshot), lambda: True, lambda: pixels)
    if prepare is None:
        return look.PictureRequest(screen, PictureBudget())

    return look.PictureRequest(screen, PictureBudget(), prepare)


def test_closing_before_take_reads_nothing_and_leaves_no_picture() -> None:
    pixels = WindowNumberPixels(new_image())
    snapshot = bare_window()
    elements_before = list(snapshot.elements)
    request = make_request(snapshot, pixels)

    request.close()

    assert request.take(snapshot) is None
    assert pixels.grabs == pixels.reads == 0
    assert request.budget.taken == 0
    assert snapshot.elements == elements_before


def test_closing_from_the_preparation_worker_rejects_without_a_stale_pending_picture() -> None:
    barrier = Barrier(2)
    pixels = PairedPixels(new_image(), barrier)
    snapshot = bare_window()
    elements_before = list(snapshot.elements)
    request = make_request(snapshot, pixels)
    prepare = PairedPrepare(barrier, on_prepared=request.close)
    request.prepare = prepare

    picture = request.take(snapshot)

    assert picture is None
    assert pixels.overlapped and prepare.overlapped
    assert pixels.grabs == 1
    assert pixels.levels == ["accurate", "fast"]
    assert prepare.calls == 1
    assert snapshot.elements == elements_before
    assert prepare.picture is not None and not request.ok_to_send(snapshot, prepare.picture)
    assert live_prepare_workers() == []


def test_a_verification_exception_rejects_without_mutating_the_snapshot_or_pending_picture() -> None:
    barrier = Barrier(2)
    pixels = PairedPixels(new_image(), barrier, error=RuntimeError("recognition failed"))
    prepare = PairedPrepare(barrier)
    snapshot = bare_window()
    elements_before = list(snapshot.elements)
    request = make_request(snapshot, pixels, prepare)

    picture = request.take(snapshot)

    assert picture is None
    assert pixels.overlapped and prepare.overlapped
    assert pixels.grabs == 1
    assert pixels.levels == ["accurate"]
    assert prepare.calls == 1
    assert snapshot.elements == elements_before
    assert prepare.picture is not None and not request.ok_to_send(snapshot, prepare.picture)
    assert live_prepare_workers() == []


def test_a_verification_failure_propagates_only_after_the_preparation_worker_ends() -> None:
    preparing, release = Event(), Event()
    failed, finished = Event(), Event()
    errors: list[str] = []

    def prepare() -> str:
        preparing.set()
        assert release.wait(timeout=TIMEOUT_IN_SECONDS)
        return "prepared"

    def verify() -> str:
        assert preparing.wait(timeout=TIMEOUT_IN_SECONDS)
        failed.set()
        raise RuntimeError("verification failed")

    def run() -> None:
        try:
            pipeline.overlap(prepare, verify)
        except RuntimeError as error:
            errors.append(str(error))
        finally:
            finished.set()

    runner = Thread(target=run, name="vision-race-runner")
    runner.start()
    try:
        assert failed.wait(timeout=TIMEOUT_IN_SECONDS)
        assert not finished.is_set()
    finally:
        release.set()
        runner.join(timeout=TIMEOUT_IN_SECONDS)

    assert not runner.is_alive()
    assert errors == ["verification failed"]
    assert live_prepare_workers() == []


class FastFailingPixels(WindowNumberPixels):
    def __init__(self, image: object) -> None:
        super().__init__(image)
        self.levels: list[str] = []

    def read_text(self, image: object, languages: Sequence[str] | None = None, min_confidence: float = 0.4,
                  max_words_per_line: int = 8, level: str = "ui") -> list[tuple[str, list[float]]]:
        assert image is self.image
        self.reads += 1
        self.levels.append(level)
        if level == "fast":
            raise RuntimeError("recognition failed")

        return [("Draw", [0.1, 0.1, 0.2, 0.1])]


def test_a_failing_fast_ocr_pass_rejects_without_a_send_or_another_capture() -> None:
    pixels = FastFailingPixels(new_image())
    snapshot = bare_window()
    request = make_request(snapshot, pixels)

    picture = request.take(snapshot)

    assert picture is None
    assert pixels.grabs == 1
    assert pixels.levels == ["accurate", "fast"]
    assert not request.ok_to_send(snapshot, look.Picture("unverified", 2, 1, 1, 0))


def test_a_capture_exception_returns_no_picture_and_leaves_the_snapshot_unchanged() -> None:
    pixels = FailingGrabPixels(APP["pid"], new_image(), WINDOW.copy())
    snapshot = bare_window()
    elements_before = list(snapshot.elements)
    request = make_request(snapshot, pixels)

    assert request.take(snapshot) is None
    assert pixels.grabs == 1 and pixels.reads == 0
    assert snapshot.elements == elements_before
    assert live_prepare_workers() == []


def test_a_changed_window_during_overlap_rejects_without_a_pending_picture() -> None:
    barrier = Barrier(2)
    pixels = PairedPixels(new_image(), barrier)
    pixels.on_verified = lambda: setattr(pixels, "window_number", WINDOW_NUMBER + 1)
    prepare = PairedPrepare(barrier)
    snapshot = bare_window()
    elements_before = list(snapshot.elements)
    request = make_request(snapshot, pixels, prepare)

    picture = request.take(snapshot)

    assert picture is None
    assert pixels.overlapped and prepare.overlapped
    assert snapshot.elements == elements_before
    assert prepare.picture is not None and not request.ok_to_send(snapshot, prepare.picture)
    assert live_prepare_workers() == []


def test_a_changed_window_after_take_rejects_the_pending_picture_before_send() -> None:
    pixels = WindowNumberPixels(new_image())
    snapshot = bare_window()
    request = make_request(snapshot, pixels)
    picture = request.take(snapshot)
    assert picture is not None

    pixels.window_number = WINDOW_NUMBER + 1

    assert not request.ok_to_send(snapshot, picture)
    assert not request.ok_to_send(snapshot, picture)


def test_closing_the_request_clears_an_already_taken_picture() -> None:
    pixels = WindowNumberPixels(new_image())
    snapshot = bare_window()
    request = make_request(snapshot, pixels)
    picture = request.take(snapshot)
    assert picture is not None

    request.close()

    assert not request.ok_to_send(snapshot, picture)
    assert request.take(snapshot) is None
    assert pixels.grabs == 1
