import pytest

from runtime.axtree import Snapshot
from runtime.binding import Binding
from runtime.fast import config
from runtime.picturebudget import PictureContext, capture_context
from runtime.picturescreen import PictureScreen
from tests.support.vision_pixels import FRAME, LegacyPixels, Pixels

APP = {"pid": 4, "bundle_id": "org.example.board"}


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


def test_a_part_of_a_window_is_taken_only_while_looking_is_allowed() -> None:
    class PartPixels(Pixels):
        def grab_window(self, window_number: int, part: list[float] | None = None) -> object:
            super().grab_window(window_number)
            return part

    pixels, consent = PartPixels(), [True]
    screen = PictureScreen(Reader(), lambda: consent[0], lambda: pixels)

    captured = screen.capture_part(7, (10.0, 20.0, 12.0, 12.0))
    consent[0] = False

    assert captured is not None and captured.image == [10.0, 20.0, 12.0, 12.0]
    assert screen.capture_part(7, (10.0, 20.0, 12.0, 12.0)) is None and pixels.grabs == 1


def test_a_host_without_exact_capture_gives_no_part_of_a_window() -> None:
    pixels = LegacyPixels()

    assert PictureScreen(Reader(), lambda: True, lambda: pixels).capture_part(7, (0.0, 0.0, 12.0, 12.0)) is None
    assert pixels.grabs == 0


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
