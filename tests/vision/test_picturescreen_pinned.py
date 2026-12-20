from collections.abc import Iterator

import pytest

from runtime import target as command_target
from runtime.axtree import Snapshot
from runtime.binding import Binding
from runtime.fast import config
from runtime.picturebudget import take_context
from runtime.picturescreen import PictureScreen
from tests.support.vision_pixels import FRAME, Pixels

BOARD = {"pid": 4, "bundle_id": "org.example.board", "name": "Board", "path": "/Applications/Board.app"}
BROWSER = {"pid": 9, "bundle_id": "org.example.browser", "name": "Browser", "path": "/Applications/Browser.app"}
WINDOW_NUMBER = 7


class Accessibility:
    def app_element(self, pid: int) -> int:
        return pid

    def attr_raw(self, handle: object, name: str) -> object:
        if name in ("AXFocusedWindow", "AXMainWindow"):
            return "board" if handle == BOARD["pid"] else None
        return "AXWindow" if name == "AXRole" else None

    def attr(self, handle: object, name: str) -> object:
        return WINDOW_NUMBER if name == "AXWindowNumber" else None


class Reader:
    def __init__(self) -> None:
        self.ax = Accessibility()
        self.front = dict(BOARD)

    def actual_front(self) -> dict[str, object]:
        return dict(self.front)


@pytest.fixture(autouse=True)
def looking_without_the_strict_gates(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setitem(config(), "look", {"enabled": True, "always": True, "strict": False})
    monkeypatch.setitem(config(), "background", {"enabled": True, "bring_forward": True})
    yield
    command_target.clear()


def _board_context():
    context = take_context(Snapshot(app=BOARD, window="Board", binding=Binding("board")))
    assert context is not None
    return context


def test_a_pinned_window_behind_another_app_is_still_pictured() -> None:
    reader, pixels = Reader(), Pixels()
    assert command_target.pin_window(reader) is not None
    reader.front = dict(BROWSER)

    screen = PictureScreen(reader, lambda: True, lambda: pixels)

    assert screen.grab(_board_context()) == (pixels.image, FRAME)
    assert pixels.grabs == 1


def test_an_unpinned_window_behind_another_app_is_not_pictured() -> None:
    reader, pixels = Reader(), Pixels()
    reader.front = dict(BROWSER)

    screen = PictureScreen(reader, lambda: True, lambda: pixels)

    assert screen.grab(_board_context()) == (None, None)
    assert pixels.grabs == 0
