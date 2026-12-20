from __future__ import annotations

from collections.abc import Sequence

import pytest

from runtime.axtree import Snapshot
from runtime.binding import Binding
from runtime.fast import config
from runtime.picturebudget import PictureContext, capture_context
from runtime.picturescreen import Captured, PictureScreen

APP = {"pid": 4, "bundle_id": "org.example.board"}
FRAME = [0.0, 0.0, 60.0, 60.0]
BOX = [0.1, 0.1, 0.2, 0.1]
SAFE = [("Draw", BOX)]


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


class LeveledPixels:
    def __init__(self, accurate: object, fast: object) -> None:
        self.accurate = accurate
        self.fast = fast
        self.image = object()
        self.grabs = 0
        self.reads: list[tuple[object, str]] = []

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
        self.reads.append((image, level))
        outcome = {"accurate": self.accurate, "fast": self.fast, "ui": self.fast}[level]
        if isinstance(outcome, Exception):
            raise outcome

        return outcome

    @property
    def levels(self) -> list[str]:
        return [level for _, level in self.reads]


def _context() -> PictureContext:
    context = capture_context(Snapshot(app=APP, window="Board", binding=Binding("board")))
    assert context is not None
    return context


def _captured(accurate: object, fast: object) -> tuple[PictureScreen, LeveledPixels, Captured]:
    pixels = LeveledPixels(accurate, fast)
    screen = PictureScreen(Reader(), lambda: True, lambda: pixels)
    captured = screen.capture(_context())

    assert captured is not None

    return screen, pixels, captured


def test_cloud_text_requires_accurate_then_fast_on_the_same_captured_frame() -> None:
    screen, pixels, captured = _captured(SAFE, [("Save", BOX)])

    assert screen.is_safe_text(captured)

    assert pixels.grabs == 1
    assert pixels.levels == ["accurate", "fast"]
    assert captured.image is pixels.image
    assert all(image is pixels.image for image, _ in pixels.reads)


def test_a_sensitive_accurate_read_blocks_even_when_default_ui_would_be_safe() -> None:
    screen, pixels, captured = _captured([("Password", BOX)], SAFE)

    assert not screen.is_safe_text(captured)

    assert pixels.grabs == 1
    assert pixels.levels == ["accurate"]


@pytest.mark.parametrize(
    "accurate",
    [
        [("Enter your pass", BOX), ("word hint", BOX)],
        [("pass", BOX), ("word", BOX)],
        [("CV", BOX), ("V", BOX)],
        [("word", [0.4, 0.1, 0.2, 0.1]), ("pass", [0.1, 0.1, 0.2, 0.1])],
    ],
)
def test_fragmented_sensitive_accurate_labels_block_before_fast(
    accurate: list[tuple[str, list[float]]],
) -> None:
    screen, pixels, captured = _captured(accurate, SAFE)

    assert not screen.is_safe_text(captured)

    assert pixels.grabs == 1
    assert pixels.levels == ["accurate"]


@pytest.mark.parametrize(
    "fast",
    [
        [("Password", BOX)],
        [("Contraseña", BOX)],
        [("pass", BOX), ("word", BOX)],
        [("CV", BOX), ("V", BOX)],
        [("4111 1111", BOX), ("1111 1111", BOX)],
    ],
)
def test_a_sensitive_fast_read_blocks_a_safe_accurate_frame(
    fast: list[tuple[str, list[float]]],
) -> None:
    screen, pixels, captured = _captured(SAFE, fast)

    assert not screen.is_safe_text(captured)

    assert pixels.grabs == 1
    assert pixels.levels == ["accurate", "fast"]


@pytest.mark.parametrize(
    "accurate",
    [
        [],
        [("", BOX)],
        [("   \n\t", BOX)],
        None,
        "Draw",
        {"Draw": BOX},
        ["Draw"],
        [("Draw",)],
        [("Draw", [0.1, 0.2, 0.3])],
        [("Draw", [0.1, "0.2", 0.3, 0.4])],
        [("Draw", [True, 0.2, 0.3, 0.4])],
        [("Draw", [float("nan"), 0.2, 0.3, 0.4])],
    ],
)
def test_empty_or_malformed_accurate_labels_block_without_fast(accurate: object) -> None:
    screen, pixels, captured = _captured(accurate, SAFE)

    assert not screen.is_safe_text(captured)

    assert pixels.grabs == 1
    assert pixels.levels == ["accurate"]


@pytest.mark.parametrize(
    "fast",
    [
        [],
        [("", BOX)],
        [("   \n\t", BOX)],
    ],
)
def test_empty_fast_labels_do_not_block_a_safe_accurate_frame(
    fast: list[tuple[str, list[float]]],
) -> None:
    screen, pixels, captured = _captured(SAFE, fast)

    assert screen.is_safe_text(captured)

    assert pixels.grabs == 1
    assert pixels.levels == ["accurate", "fast"]


@pytest.mark.parametrize(
    "fast",
    [
        None,
        "Draw",
        {"Draw": BOX},
        ["Draw"],
        [("Draw",)],
        [(None, BOX)],
        [("Draw", [0.1, 0.2, 0.3])],
        [("Draw", [float("nan"), 0.2, 0.3, 0.4])],
    ],
)
def test_malformed_fast_labels_block_a_safe_accurate_frame(fast: object) -> None:
    screen, pixels, captured = _captured(SAFE, fast)

    assert not screen.is_safe_text(captured)

    assert pixels.grabs == 1
    assert pixels.levels == ["accurate", "fast"]


def test_an_accurate_ocr_exception_blocks_without_calling_fast() -> None:
    screen, pixels, captured = _captured(RuntimeError("accurate failed"), SAFE)

    assert not screen.is_safe_text(captured)

    assert pixels.grabs == 1
    assert pixels.levels == ["accurate"]


def test_a_fast_ocr_exception_blocks_after_a_safe_accurate_pass() -> None:
    screen, pixels, captured = _captured(SAFE, RuntimeError("fast failed"))

    assert not screen.is_safe_text(captured)

    assert pixels.grabs == 1
    assert pixels.levels == ["accurate", "fast"]
