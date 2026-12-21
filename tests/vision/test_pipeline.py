from __future__ import annotations

from collections.abc import Callable, Sequence
from threading import Barrier

import pytest
from PIL import Image

from runtime import look
from runtime.axtree import Element, Snapshot
from runtime.fast import config
from runtime.picturebudget import PictureBudget
from runtime.picturescreen import PictureScreen
from tests.support.vision_capture import BOARD, WINDOW, PictureReader, WindowPixels

APP = {"name": "Chrome", "bundle_id": "com.google.Chrome", "pid": 7}
TIMEOUT_IN_SECONDS = 2.0


@pytest.fixture(autouse=True)
def strict_looking(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pin the shipped privacy gates on: what this file checks is what they refuse."""
    monkeypatch.setitem(config(), "look", {"enabled": True, "always": True, "strict": True})


def bare_window() -> Snapshot:
    return Snapshot(app=APP.copy(), window="Board", binding=BOARD, elements=[
        Element(1, "AXButton", "button", "Draw", frame=[10.0, 10.0, 30.0, 30.0], handle="button"),
    ])


class SyncedPixels(WindowPixels):
    def __init__(self, image: object, barrier: Barrier, words: str,
                 on_verified: Callable[[], None] | None = None) -> None:
        super().__init__(APP["pid"], image, WINDOW.copy())
        self.barrier = barrier
        self.words = words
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

        return [(self.words, [0.1, 0.1, 0.2, 0.1])] if self.words else []


class SyncedPrepare:
    def __init__(self, image: object, barrier: Barrier, should_fail: bool = False) -> None:
        self.image = image
        self.barrier = barrier
        self.should_fail = should_fail
        self.calls = 0
        self.overlapped = False
        self.picture: look.Picture | None = None

    def __call__(self, whole: object, window_frame: list[float], shown: Element, started: float) -> look.Picture:
        self.calls += 1
        assert whole is self.image
        self.barrier.wait(timeout=TIMEOUT_IN_SECONDS)
        self.overlapped = True
        if self.should_fail:
            raise RuntimeError("preparation failed")

        self.picture = look.Picture("data:image/jpeg;base64,prepared", shown.id, 600, 400, 1.0)
        return self.picture


class GrabbingPixels(WindowPixels):
    def __init__(self, image: object, on_grab: Callable[[], None]) -> None:
        super().__init__(APP["pid"], image, WINDOW.copy())
        self.on_grab = on_grab

    def grab_window(self, window_number: int) -> object:
        image = super().grab_window(window_number)
        self.on_grab()
        return image


class CountingPrepare:
    def __init__(self) -> None:
        self.calls = 0

    def __call__(self, whole: object, window_frame: list[float], shown: Element, started: float) -> look.Picture:
        self.calls += 1
        return look.Picture("data:image/jpeg;base64,prepared", shown.id, 600, 400, 1.0)


def make_request(snapshot: Snapshot, pixels: WindowPixels,
                 prepare: Callable[[object, list[float], Element, float], look.Picture] | None = None
                 ) -> look.PictureRequest:
    screen = PictureScreen(PictureReader(snapshot), lambda: True, lambda: pixels)
    if prepare is None:
        return look.PictureRequest(screen, PictureBudget())

    return look.PictureRequest(screen, PictureBudget(), prepare)


def test_preparation_overlaps_ocr_on_the_same_immutable_frame() -> None:
    image = Image.new("RGB", (1600, 1200), "white")
    barrier = Barrier(2)
    pixels, prepare = SyncedPixels(image, barrier, "Draw"), SyncedPrepare(image, barrier)
    snapshot = bare_window()
    request = make_request(snapshot, pixels, prepare)

    picture = request.take(snapshot)

    assert picture == prepare.picture and picture.observation is not None
    assert pixels.overlapped and prepare.overlapped
    assert pixels.grabs == 1
    assert pixels.levels == ["accurate", "fast"]
    assert prepare.calls == 1
    assert len(snapshot.elements) == 2 and snapshot.get(picture.element_id) is not None
    assert request.ok_to_send(snapshot, picture)


def test_pipeline_result_matches_sequential_render() -> None:
    image = Image.new("RGB", (1600, 1200), "white")
    reference_snapshot = bare_window()
    reference = look.take(reference_snapshot, lambda pid: (image, WINDOW.copy()), lambda: True)
    assert reference is not None

    snapshot = bare_window()
    pixels = WindowPixels(APP["pid"], image, WINDOW.copy())
    picture = make_request(snapshot, pixels).take(snapshot)

    assert picture is not None
    assert (picture.data_url, picture.element_id, picture.width, picture.height) == (
        reference.data_url, reference.element_id, reference.width, reference.height)
    assert pixels.grabs == 1
    assert pixels.levels == ["accurate", "fast"]


@pytest.mark.parametrize("words", ["", "Password"])
def test_rejected_words_never_mutate_the_snapshot_or_register_a_picture(words: str) -> None:
    image = Image.new("RGB", (1600, 1200), "white")
    barrier = Barrier(2)
    pixels, prepare = SyncedPixels(image, barrier, words), SyncedPrepare(image, barrier)
    snapshot = bare_window()
    elements_before = list(snapshot.elements)
    request = make_request(snapshot, pixels, prepare)

    picture = request.take(snapshot)

    assert picture is None
    assert pixels.overlapped and prepare.overlapped and prepare.calls == 1
    assert snapshot.elements == elements_before
    assert not request.ok_to_send(snapshot, look.Picture("unverified", 2, 1, 1, 0))
    assert pixels.grabs == 1 and pixels.levels == ["accurate"]


def test_a_changed_screen_flag_rejects_the_prepared_picture_without_mutating_the_snapshot() -> None:
    image = Image.new("RGB", (1600, 1200), "white")
    barrier = Barrier(2)
    changed = [False]
    pixels = SyncedPixels(image, barrier, "Draw", on_verified=lambda: changed.__setitem__(0, True))
    prepare = SyncedPrepare(image, barrier)
    snapshot = bare_window()
    elements_before = list(snapshot.elements)
    request = make_request(snapshot, pixels, prepare)

    picture = request.take(snapshot, lambda: changed[0])

    assert picture is None
    assert pixels.overlapped and prepare.overlapped
    assert snapshot.elements == elements_before


def test_a_window_identity_change_during_overlap_rejects_without_mutating_the_snapshot() -> None:
    image = Image.new("RGB", (1600, 1200), "white")
    barrier = Barrier(2)
    pixels = SyncedPixels(image, barrier, "Draw")
    pixels.on_verified = lambda: setattr(pixels, "pid", APP["pid"] + 1)
    prepare = SyncedPrepare(image, barrier)
    snapshot = bare_window()
    elements_before = list(snapshot.elements)
    request = make_request(snapshot, pixels, prepare)

    picture = request.take(snapshot)

    assert picture is None
    assert pixels.overlapped and prepare.overlapped
    assert snapshot.elements == elements_before


def test_closing_the_request_during_overlap_discards_without_mutating_the_snapshot() -> None:
    image = Image.new("RGB", (1600, 1200), "white")
    barrier = Barrier(2)
    requests: list[look.PictureRequest] = []
    pixels = SyncedPixels(image, barrier, "Draw", on_verified=lambda: requests[0].close())
    prepare = SyncedPrepare(image, barrier)
    snapshot = bare_window()
    elements_before = list(snapshot.elements)
    request = make_request(snapshot, pixels, prepare)
    requests.append(request)

    picture = request.take(snapshot)

    assert picture is None
    assert pixels.overlapped and prepare.overlapped
    assert prepare.picture is not None
    assert not request.ok_to_send(snapshot, prepare.picture)
    assert snapshot.elements == elements_before


def test_a_preparation_failure_joins_verification_and_leaves_the_snapshot_unchanged() -> None:
    image = Image.new("RGB", (1600, 1200), "white")
    barrier = Barrier(2)
    pixels = SyncedPixels(image, barrier, "Draw")
    prepare = SyncedPrepare(image, barrier, should_fail=True)
    snapshot = bare_window()
    elements_before = list(snapshot.elements)
    request = make_request(snapshot, pixels, prepare)

    picture = request.take(snapshot)

    assert picture is None
    assert pixels.overlapped and prepare.overlapped
    assert snapshot.elements == elements_before


def test_a_changed_watch_during_capture_skips_ocr_and_preparation() -> None:
    image = Image.new("RGB", (1600, 1200), "white")
    changed = [False]
    pixels = GrabbingPixels(image, lambda: changed.__setitem__(0, True))
    prepare = CountingPrepare()
    snapshot = bare_window()
    elements_before = list(snapshot.elements)
    request = make_request(snapshot, pixels, prepare)

    picture = request.take(snapshot, lambda: changed[0])

    assert picture is None
    assert pixels.grabs == 1 and pixels.levels == [] and prepare.calls == 0
    assert snapshot.elements == elements_before


def test_revoking_consent_during_capture_skips_ocr_and_preparation() -> None:
    image = Image.new("RGB", (1600, 1200), "white")
    allowed = [True]
    pixels = GrabbingPixels(image, lambda: allowed.__setitem__(0, False))
    prepare = CountingPrepare()
    snapshot = bare_window()
    elements_before = list(snapshot.elements)
    screen = PictureScreen(PictureReader(snapshot), lambda: allowed[0], lambda: pixels)
    request = look.PictureRequest(screen, PictureBudget(), prepare)

    picture = request.take(snapshot)

    assert picture is None
    assert pixels.grabs == 1 and pixels.levels == [] and prepare.calls == 0
    assert snapshot.elements == elements_before


def test_a_picture_can_only_be_sent_for_its_original_snapshot() -> None:
    image = Image.new("RGB", (1600, 1200), "white")
    snapshot = bare_window()
    request = make_request(snapshot, WindowPixels(APP["pid"], image, WINDOW.copy()))

    picture = request.take(snapshot)
    assert picture is not None

    other = bare_window()
    other.window = "Other"

    assert not request.ok_to_send(other, picture)
