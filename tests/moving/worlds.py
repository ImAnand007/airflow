from __future__ import annotations

import time
from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext

from PIL import Image

from runtime import look
from runtime.actions import Action, parse
from runtime.axtree import Snapshot
from runtime.moving.dispatch import send
from runtime.picturebudget import PictureBudget
from runtime.picturescreen import PictureScreen
from runtime.planner import Call
from runtime.result import DONE, Result
from runtime.safety import StopFlag
from runtime.session import FrontContext, Report, Session
from runtime.snapshot import Element
from runtime.surface import SURFACE_KIND
from tests.moving.fakes import scene
from tests.support.vision_capture import BOARD, PictureReader, WindowPixels
from tests.support.waiting import wait_until

FRAME = [0.0, 0.0, 1324.0, 868.0]
SPEED_IN_POINTS = 260
VIEWS_THAT_TELL = 4


def page(*elements: Element, **fields: object) -> Snapshot:
    """A page with one drawn surface, and these controls of its own around it."""
    surface = Element(1, "AXImage", SURFACE_KIND, "drawing", frame=[0.0, 120.0, 1324.0, 748.0], handle="surface",
                      in_web=True)
    app = {"name": "Browser", "bundle_id": "com.example.browser", "pid": 7}

    return Snapshot(app=app, window="Board", binding=BOARD, elements=[surface, *elements], **fields)


class LivePixels(WindowPixels):
    """A window whose picture is drawn again at every capture."""

    def __init__(self, draw: Callable[[float], Image.Image]) -> None:
        super().__init__(7, draw(0.0), FRAME)
        self.draw, self.started = draw, time.monotonic()
        self.fitted: list[tuple[int, int]] = []

    def grab_window(self, window_number: int, part: list[float] | None = None) -> Image.Image:
        drawn = self.draw(time.monotonic() - self.started)
        if part is not None:
            x, y, width, height = part
            return drawn.crop((round(x), round(y), round(x + width), round(y + height)))

        self.image = drawn

        return super().grab_window(window_number)

    def pointer_fitted_picture(self, image: object, frame: list[float], size: tuple[int, int]) -> object | None:
        self.fitted.append(size)

        return super().pointer_fitted_picture(image, frame, size)


def crawling(at: float) -> Image.Image:
    """Something small that goes across the window by itself, over and over."""
    return scene((100 + SPEED_IN_POINTS * at % 1000, 400, 45, 12))


class Light:
    """A lamp at 350 600 that is turned on some seconds after the planner was first asked, or never."""

    PLACE = (330, 580, 40, 40)

    def __init__(self, comes_on_after: float | None) -> None:
        self.comes_on_after = comes_on_after
        self.on_at: float | None = None

    def begin(self) -> None:
        if self.on_at is None and self.comes_on_after is not None:
            self.on_at = time.monotonic() + self.comes_on_after

    def draw(self, _: float) -> Image.Image:
        is_on = self.on_at is not None and time.monotonic() >= self.on_at

        return scene(self.PLACE) if is_on else scene()


def quiet(at: float) -> Image.Image:
    """A window where nothing moves."""
    return scene((300, 400, 45, 12))


class Worm:
    """Something small that goes on by itself in the way of the last arrow key."""

    WAYS = {"up": (0, -1), "down": (0, 1), "left": (-1, 0), "right": (1, 0)}
    LENGTH, THICKNESS, SPEED_IN_POINTS = 40, 8, 120

    def __init__(self, x: float, y: float, way: str) -> None:
        self.turns = [(time.monotonic(), x, y, way)]      # each since when, from where and which way its front goes

    def steer(self, way: str) -> None:
        now = time.monotonic()
        self.turns.append((now, *self.front(now), way))

    def front(self, now: float) -> tuple[float, float]:
        """Where the middle of its front edge is, on the way of its last turn."""
        since, x, y, way = self.turns[-1]
        across, down = self.WAYS[way]
        gone = self.SPEED_IN_POINTS * (now - since)

        return x + across * gone, y + down * gone

    def draw(self, _: float) -> Image.Image:
        (x, y), (across, down) = self.front(time.monotonic()), self.WAYS[self.turns[-1][3]]
        left, right = sorted((x, x - across * self.LENGTH)) if across else (x - self.THICKNESS / 2, x + self.THICKNESS / 2)
        top, bottom = sorted((y, y - down * self.LENGTH)) if down else (y - self.THICKNESS / 2, y + self.THICKNESS / 2)

        return scene((left, top, right - left, bottom - top))


class Planner:
    cloud = sees_content = True

    def __init__(self, replies: tuple[str, ...], pixels: LivePixels, slow_turns: int) -> None:
        self.replies, self.pixels, self.slow_turns = list(replies), pixels, slow_turns
        self.turns: list[dict[str, object]] = []
        self.on_asked: Callable[[], None] = lambda: None
        self.last = Call()

    def plan(self, lang: str, transcript: str, snapshot: Snapshot, history: list[str], notes: list[str] | None = None,
             picture: str | None = None, system: str | None = None):
        self.turns.append({"history": list(history), "notes": list(notes or []), "picture": picture,
                           "at": time.monotonic()})
        self.on_asked()
        self.last = Call(provider="fake", model="fake", has_picture=picture is not None)
        reply = self.replies.pop(0) if self.replies else "done"
        seen = self.pixels.grabs
        if len(self.turns) <= self.slow_turns:
            wait_until(lambda: self.pixels.grabs >= seen + VIEWS_THAT_TELL)
        yield from parse(reply)


class Hands:
    dry_run, confirmer = False, "direct"
    point_origin: list[float] | None = None

    def __init__(self, reader: PictureReader) -> None:
        self.reader, self.stop, self.review = reader, StopFlag(), None
        self.ran: list[tuple[str, bool, float]] = []
        self.sent, self.sent_at = 0, 0.0
        self.on_line: Callable[[Action], None] = lambda action: None     # what a line does to the window

    def run(self, action: Action, snapshot: Snapshot, lang: str, wait: bool = True, moment=None) -> Result:
        sent = self.sent
        result = Result(DONE, action.line()) if moment is None else send(self, action, snapshot, moment)
        if result.ok:
            at = time.monotonic() if self.sent == sent else self.sent_at
            self.ran.append((action.line(), moment is not None, at))
            self.on_line(action)

        return result

    def focus_acting(self) -> AbstractContextManager[object]:
        return nullcontext()

    def _press(self, combo: str) -> bool:
        self.sent, self.sent_at = self.sent + 1, time.monotonic()
        return True

    def _click(self, x: float, y: float, count: int = 1, button: str = "left", settle_s: float = 0.0) -> bool:
        return self._press("click")


class LiveSession(Session):
    def __init__(self, *replies: str, draw: Callable[[float], Image.Image] = crawling,
                 slow_turns: int = 1, shown: Snapshot | None = None, hands: type = Hands) -> None:
        """Set up a planner that says these replies on a window that is drawn all the time.

        Args:
            replies: What the planner says, turn by turn.
            draw: The window at a time since it was opened.
            slow_turns: How many replies take long enough for the window to be watched meanwhile.
            shown: What its tree says, a page with one drawn surface when left out.
            hands: What makes the executor of the lines from the reader.
        """
        self.shown = shown or page()
        self.pixels = LivePixels(draw)
        self.window_reads = self.front_reads = 0
        reader = PictureReader(self.shown)
        reader.pump = time.sleep
        super().__init__(Planner(replies, self.pixels, slow_turns), hands(reader), reader, max_rounds=6, settle_s=0.7,
                         log=lambda _: None, watch_factory=lambda: None)
        screen = PictureScreen(reader, look.is_enabled, lambda: self.pixels)
        self.picture_request = look.PictureRequest(screen, PictureBudget())

    def _read_front(self, heard: object) -> Snapshot:
        self.front_reads += 1
        return self.shown

    def _window_only(self) -> Snapshot:
        self.window_reads += 1
        return self.shown

    def _front_context(self) -> FrontContext:
        return FrontContext(BOARD.url)

    def _where(self, snapshot: Snapshot, cloud: bool, front: FrontContext | None = None) -> str:
        return ""

    def _write(self, report: Report) -> None:
        return None

    def sent_at_once(self) -> list[bool]:
        """Whether each line that ran was sent at its moment, with nothing read before it."""
        return [is_at_once for _, is_at_once, _ in self.ex.ran]
