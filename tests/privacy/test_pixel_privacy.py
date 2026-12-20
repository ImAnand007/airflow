from __future__ import annotations

from collections.abc import Sequence

import pytest

from runtime import ocrprivacy
from runtime.axtree import Snapshot
from runtime.binding import Binding
from runtime.fast import config
from runtime.picturebudget import PictureContext, capture_context
from runtime.picturescreen import Captured, PictureScreen

APP = {"pid": 4, "bundle_id": "org.example.board"}
FRAME = [0.0, 0.0, 60.0, 60.0]
BOX = [0.1, 0.1, 0.2, 0.1]


@pytest.fixture(autouse=True)
def strict_looking(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pin the shipped privacy gates on: what this file checks is what they refuse."""
    monkeypatch.setitem(config(), "look", {"enabled": True, "always": True, "strict": True})


class Accessibility:
    def app_element(self, pid: int) -> int:
        return pid

    def attr_raw(self, handle: object, name: str) -> object:
        assert name == "AXFocusedWindow"
        return "board"

    def attr(self, handle: object, name: str) -> int:
        assert name == "AXWindowNumber"
        return 7


class Reader:
    ax = Accessibility()

    def actual_front(self) -> dict[str, object]:
        return dict(APP)


class Pixels:
    def __init__(self, labels: object) -> None:
        self.labels = labels
        self.image = object()
        self.grabs = 0
        self.reads = 0
        self.levels: list[str] = []

    def available(self) -> bool:
        return True

    def window_of(self, pid: int) -> tuple[int, list[float]]:
        return 7, FRAME.copy()

    def grab_window(self, window_number: int) -> object:
        self.grabs += 1
        return self.image if window_number == 7 else None

    def read_text(self, image: object, languages: Sequence[str] | None = None, min_confidence: float = 0.4,
                  max_words_per_line: int = 8, level: str = "ui") -> object:
        assert image is self.image
        self.reads += 1
        self.levels.append(level)
        return self.labels


def _context() -> PictureContext:
    context = capture_context(Snapshot(app=APP, window="Board", binding=Binding("board")))
    assert context is not None
    return context


def _captured(labels: object) -> tuple[PictureScreen, Pixels, Captured]:
    pixels = Pixels(labels)
    screen = PictureScreen(Reader(), lambda: True, lambda: pixels)
    captured = screen.capture(_context())

    assert captured is not None

    return screen, pixels, captured


def test_well_formed_safe_labels_allow_a_captured_picture_with_accurate_then_fast() -> None:
    screen, pixels, captured = _captured([("Draw", BOX), ("Save", BOX)])

    assert screen.is_safe_text(captured)
    assert pixels.grabs == 1
    assert pixels.levels == ["accurate", "fast"]


def test_without_strict_a_sensitive_frame_is_not_read_at_all(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(config(), "look", {"enabled": True, "always": True, "strict": False})
    screen, pixels, captured = _captured([("Contraseña", BOX)])

    assert screen.is_safe_text(captured)
    assert pixels.levels == []


@pytest.mark.parametrize(
    "labels",
    [
        [("Enter your pass", BOX), ("word hint", BOX)],
        [("pass", BOX), ("word", BOX)],
        [("CV", BOX), ("V", BOX)],
        [("contra", BOX), ("seña", BOX)],
        [("Private", BOX), ("Browsing", BOX)],
        [("4111 1111", BOX), ("1111 1111", BOX)],
    ],
)
def test_sensitive_fragments_across_labels_block_a_captured_picture(
    labels: list[tuple[str, list[float]]],
) -> None:
    screen, _, captured = _captured(labels)

    assert not screen.is_safe_text(captured)


def test_fragments_are_checked_in_reading_order_before_cloud_send() -> None:
    labels = [("word", [0.4, 0.1, 0.2, 0.1]), ("pass", [0.1, 0.1, 0.2, 0.1])]
    screen, _, captured = _captured(labels)

    assert not screen.is_safe_text(captured)


@pytest.mark.parametrize(
    "labels",
    [
        [("Password", BOX)],
        [("Contraseña", BOX)],
        [("Card number 4111 1111 1111 1111", BOX)],
        [("4111-1111-1111-1111", BOX)],
    ],
)
def test_previously_detected_sensitive_labels_stay_blocked(
    labels: list[tuple[str, list[float]]],
) -> None:
    screen, _, captured = _captured(labels)

    assert not screen.is_safe_text(captured)


@pytest.mark.parametrize(
    "labels",
    [
        [],
        [("", BOX)],
        [("   \n\t", BOX)],
        None,
        "Draw",
        {"Draw": BOX},
        ["Draw"],
        [("Draw",)],
        [("Draw", BOX, BOX)],
        [(None, BOX)],
        [(123, BOX)],
        [("Draw", None)],
        [("Draw", [0.1, 0.2, 0.3])],
        [("Draw", [0.1, 0.2, 0.3, 0.4, 0.5])],
        [("Draw", "0.1,0.2,0.3,0.4")],
        [("Draw", [0.1, "0.2", 0.3, 0.4])],
        [("Draw", [True, 0.2, 0.3, 0.4])],
        [("Draw", [float("nan"), 0.2, 0.3, 0.4])],
        [("Draw", [0.1, float("inf"), 0.3, 0.4])],
        [("Draw", [0.1, 0.2, float("-inf"), 0.4])],
        [("Draw", BOX), ("Safe", [0.1, 0.2, float("nan"), 0.4])],
    ],
)
def test_malformed_or_blank_labels_block_a_captured_picture(labels: object) -> None:
    screen, _, captured = _captured(labels)

    assert not screen.is_safe_text(captured)


def test_shared_label_check_detects_split_password_fragments() -> None:
    assert ocrprivacy.has_sensitive_labels([("Enter your pass", BOX), ("word hint", BOX)])


def test_local_ocr_allows_zero_labels_on_a_safe_snapshot() -> None:
    snapshot = Snapshot(app=APP, window="Board")

    assert not ocrprivacy.has_sensitive_reading([], snapshot)
    assert not ocrprivacy.has_sensitive_labels([])


def test_malformed_geometry_is_sensitive_for_local_ocr() -> None:
    assert ocrprivacy.has_sensitive_labels([("Draw", [float("nan"), 0.0, 1.0, 1.0])])
