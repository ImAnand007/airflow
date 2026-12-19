from collections.abc import Sequence

import pytest

from runtime.axtree import Snapshot
from runtime.binding import Binding
from runtime.picturebudget import PictureContext, capture_context
from runtime.picturescreen import PictureScreen

APP = {"pid": 4, "bundle_id": "org.example.board"}
FRAME = [0.0, 0.0, 60.0, 60.0]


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


class LegacyPixels:
    def __init__(self, text: str = "Draw") -> None:
        self.text = text
        self.number = 7
        self.after = 7
        self.grabs = 0
        self.image = object()
        self.frame = FRAME.copy()

    def available(self) -> bool:
        return True

    def window_of(self, pid: int) -> tuple[int, list[float]]:
        return self.number, self.frame

    def grab(self, pid: int) -> tuple[object, list[float]]:
        """Simulate another same-sized window briefly taking focus during PID lookup."""
        self.grabs += 1
        return object(), FRAME

    def read_text(self, image: object, languages: Sequence[str] | None = None, min_confidence: float = 0.4,
                  max_words_per_line: int = 8, level: str = "ui") -> list[tuple[str, list[float]]]:
        return [(self.text, FRAME)] if self.text else []


class Pixels(LegacyPixels):
    def grab_window(self, window_number: int) -> object:
        """Capture only the requested window before focus settles."""
        self.grabs += 1
        self.number = self.after

        return self.image if window_number == 7 else None


def _context() -> PictureContext:
    context = capture_context(Snapshot(app=APP, window="Board", binding=Binding("board")))
    assert context is not None
    return context


def test_a_transient_same_process_window_cannot_replace_the_verified_image() -> None:
    pixels = Pixels()
    screen = PictureScreen(Reader(), lambda: True, lambda: pixels)

    assert screen.grab(_context()) == (pixels.image, FRAME)
    assert pixels.grabs == 1


def test_a_host_without_exact_capture_never_grabs_by_process() -> None:
    pixels = LegacyPixels()
    screen = PictureScreen(Reader(), lambda: True, lambda: pixels)

    assert screen.grab(_context()) == (None, None)
    assert pixels.grabs == 0


def test_a_frame_changed_in_place_during_capture_is_rejected() -> None:
    class MovingPixels(Pixels):
        def grab_window(self, window_number: int) -> object:
            self.frame[0] += 1
            return super().grab_window(window_number)

    pixels = MovingPixels()
    screen = PictureScreen(Reader(), lambda: True, lambda: pixels)

    assert screen.grab(_context()) == (None, None)
    assert pixels.grabs == 1


@pytest.mark.parametrize("before,after,grabs", [(8, 7, 0), (7, 8, 1)])
def test_equal_frames_cannot_substitute_for_a_window_number(before: int, after: int, grabs: int) -> None:
    pixels = Pixels()
    pixels.number, pixels.after = before, after
    screen = PictureScreen(Reader(), lambda: True, lambda: pixels)

    assert screen.grab(_context()) == (None, None)
    assert pixels.grabs == grabs


@pytest.mark.parametrize("text", ["", "Contraseña", "Card number", "4111-1111-1111-1111"])
def test_unreadable_or_sensitive_pixels_are_discarded(text: str) -> None:
    pixels = Pixels(text)
    screen = PictureScreen(Reader(), lambda: True, lambda: pixels)

    assert screen.grab(_context()) == (None, None)
    assert pixels.grabs == 1
