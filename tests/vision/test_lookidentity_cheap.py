"""A take names the window cheaply while `strict` is off and reads it fully while it is on."""
from dataclasses import replace

import pytest
from PIL import Image

from runtime import look
from runtime.axtree import Element, Snapshot
from runtime.binding import Binding
from runtime.fast import config
from runtime.lookidentity import IDENTITY_CHANGED
from runtime.picturebudget import PictureBudget

APP = {"bundle_id": "com.apple.Safari", "pid": 7}
FRAME = [0.0, 0.0, 40.0, 40.0]
DOCUMENT = Binding("window", (0,), "page", "https://example.org/")


def window(texts: list[str] | None = None, binding: Binding | None = None) -> Snapshot:
    """A bound browser window with one named control."""
    control = Element(1, "AXButton", "button", "Draw", frame=FRAME)

    return Snapshot(app=dict(APP), window="Board", binding=binding or DOCUMENT, elements=[control], texts=texts or [])


class CountingScreen:
    """A screen that counts full tree reads and names its window cheaply."""

    def __init__(self, holds: bool = True) -> None:
        self.holds, self.enabled, self.reads, self.grabs = holds, True, 0, 0

    def is_enabled(self) -> bool:
        return self.enabled

    def read(self) -> Snapshot:
        self.reads += 1
        return window()

    def identity_holds(self, context: object) -> bool:
        return self.holds

    def grab(self, context: object) -> tuple[object, list[float]]:
        self.grabs += 1
        return Image.new("RGB", (40, 40)), FRAME.copy()


class ReadOnlyScreen:
    """A screen that cannot name its window and can only be read fully."""

    def __init__(self) -> None:
        self.enabled, self.reads, self.grabs = True, 0, 0

    def is_enabled(self) -> bool:
        return self.enabled

    def read(self) -> Snapshot:
        self.reads += 1
        return window()

    def grab(self, context: object) -> tuple[object, list[float]]:
        self.grabs += 1
        return Image.new("RGB", (40, 40)), FRAME.copy()


@pytest.fixture
def non_strict(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(config(), "look", {"enabled": True, "always": True, "strict": False})


@pytest.fixture
def strict(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(config(), "look", {"enabled": True, "always": True, "strict": True})


def test_a_non_strict_take_never_reads_the_whole_tree(non_strict: None) -> None:
    screen = CountingScreen()

    picture = look.PictureRequest(screen, PictureBudget()).take(window())

    assert picture is not None
    assert screen.reads == 0 and screen.grabs == 1


def test_a_non_strict_take_ignores_content_that_changed_on_the_page(non_strict: None) -> None:
    screen = CountingScreen()

    picture = look.PictureRequest(screen, PictureBudget()).take(window(texts=["a live page edit"]))

    assert picture is not None and screen.reads == 0


def test_a_strict_take_still_reads_the_whole_window(strict: None) -> None:
    screen = CountingScreen()

    picture = look.PictureRequest(screen, PictureBudget()).take(window())

    assert picture is not None and screen.reads >= 1


def test_a_screen_that_cannot_name_its_window_is_read_fully(non_strict: None) -> None:
    screen = ReadOnlyScreen()

    picture = look.PictureRequest(screen, PictureBudget()).take(window())

    assert picture is not None and screen.reads >= 1


def test_a_non_strict_take_refuses_a_changed_window_without_a_read(non_strict: None) -> None:
    screen = CountingScreen(holds=False)
    request = look.PictureRequest(screen, PictureBudget())

    assert request.take(window()) is None
    assert screen.reads == 0 and screen.grabs == 0
    assert look.why_not_taken(request) == IDENTITY_CHANGED


class MovedDocument(CountingScreen):
    """A screen whose fresh read shows another document."""

    def read(self) -> Snapshot:
        self.reads += 1
        return replace(window(), binding=Binding("window", (0,), "page", "https://other.example.org/"))


def test_a_strict_take_refuses_a_changed_document(strict: None) -> None:
    request = look.PictureRequest(MovedDocument(), PictureBudget())

    assert request.take(window()) is None
    assert look.why_not_taken(request) == IDENTITY_CHANGED
