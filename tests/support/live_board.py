import pytest
from PIL import Image

from runtime import axtree, localdraft, look, target, targetwindow
from runtime.axtree import Element, Snapshot
from runtime.binding import Binding
from runtime.live import LiveCommand
from runtime.picturescreen import PictureScreen

from .live_fakes import FakeReader
from tests.support.vision_pixels import Pixels


BOARD_APP = {"name": "Chrome", "bundle_id": "com.google.Chrome", "pid": 7}
BOARD = Binding("board", (0,), "drawing", "https://example.org/board")
BOARD_WINDOW_NUMBER = 7
READ_MARK = 4


def drawn_page() -> Snapshot:
    return Snapshot(app=BOARD_APP.copy(), window="Board", elements=[
        Element(1, "AXImage", "canvas", "drawing surface 1200 wide 700 high", frame=[0.0, 100.0, 1200.0, 700.0], in_web=True),
        *[Element(i, "AXButton", "button", name, frame=[10.0 * i, 10.0, 30.0, 30.0]) for i, name in enumerate(("Reload", "Share", "This button also zooms the window"), 2)]])


def arm_pre_read(command: LiveCommand, snapshot: Snapshot, reader, watch) -> None:
    """Make the snapshot the read taken when speech began, with its app watch and focused window."""
    heard = (watch, READ_MARK)
    actions_before = axtree.actions_count()
    window = targetwindow.window_of(reader, int(snapshot.app["pid"]))
    command.session.reader = reader
    command.pre_snap = snapshot
    command.pre_heard = (heard, actions_before)
    command.pre_read = localdraft.record(snapshot, heard, actions_before, (window, window))


class Watch:
    def __init__(self, changed, pid=BOARD_APP["pid"]):
        self.changed, self.pid, self.alive = changed, pid, True

    def changed_since(self, mark):
        return self.changed

    def has_reported(self, mark):
        return self.alive and mark > 0


class BoardAccessibility:
    def app_element(self, pid: int) -> int:
        """Identify the simulated browser process."""
        return pid

    def attr_raw(self, handle: object, name: str) -> object:
        """Expose the focused window and its document."""
        return {
            (BOARD_APP["pid"], "AXFocusedWindow"): BOARD.window,
            (BOARD.window, "AXChildren"): [BOARD.page],
        }[handle, name]

    def attr(self, handle: object, name: str) -> object:
        """Match the exact pixel window and page URL."""
        return {
            (BOARD.window, "AXWindowNumber"): BOARD_WINDOW_NUMBER,
            (BOARD.window, "AXDocument"): BOARD.url,
            (BOARD.page, "AXURL"): BOARD.url,
        }[handle, name]


class BoardReader(FakeReader):
    ax = BoardAccessibility()

    def actual_front(self) -> dict[str, object]:
        """Report the browser that owns the drawing."""
        return BOARD_APP.copy()

    front = actual_front


class BoardScreen(PictureScreen):
    def read(self) -> Snapshot:
        """Supply a fresh synthetic accessibility read for each request check."""
        snapshot = drawn_page()
        snapshot.binding = BOARD

        return snapshot


def prepare_board(command: LiveCommand, request: pytest.FixtureRequest, words: str = "Draw") -> Watch:
    """Capture the pinned board through the command's own picture request."""
    request.addfinalizer(command.close)
    reader, watch = BoardReader(), Watch(False)
    command.session.reader = reader
    command.session._listen = lambda snapshot, front=False: (watch, READ_MARK)
    assert target.pin_window(reader) is not None

    pixels = Pixels(words)
    pixels.frame = [0.0, 0.0, 1200.0, 800.0]
    pixels.image = Image.new("RGB", (1200, 800))
    screen = BoardScreen(reader, look.is_enabled, lambda: pixels)
    command.picture_request.screen = screen
    snapshot = screen.read()
    arm_pre_read(command, snapshot, reader, watch)
    command.pre_sight = command._see_ahead(snapshot)
    assert command.pre_sight is not None

    return watch
