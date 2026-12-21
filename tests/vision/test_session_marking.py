from __future__ import annotations

import base64
from io import BytesIO

import pytest
from PIL import Image

from runtime import clickmark, look, preferences, surface
from runtime.actions import parse
from runtime.axtree import Element, Snapshot
from runtime.binding import Binding
from runtime.executor import DONE, FAILED, Result
from runtime.fast import config
from runtime.picturebudget import PictureBudget
from runtime.picturescreen import PictureScreen
from runtime.planner import Call
from runtime.safety import StopFlag
from runtime.session import FrontContext, Report, Session
from tests.support.vision_capture import BOARD, PictureReader, WindowPixels

WINDOW = [0.0, 0.0, 800.0, 600.0]
SURFACE_FRAME = [100.0, 100.0, 600.0, 400.0]
GRAY = (128, 128, 128)
CLICK = (300, 200)
OTHER_BINDING = Binding("board", (0,), "page", "https://other.example.org/")


def make_snapshot(binding: Binding = BOARD, window: str = "Board") -> Snapshot:
    app = {"name": "Chrome", "bundle_id": "com.google.Chrome", "pid": 7}
    frame = list(SURFACE_FRAME)
    canvas = Element(1, "AXImage", surface.SURFACE_KIND, surface.surface_label(frame),
                     frame=frame, handle="c", in_web=True)
    button = Element(2, "AXButton", "button", "Tool", frame=[50.0, 50.0, 30.0, 30.0], handle="b", in_web=True)

    return Snapshot(app=app, window=window, binding=binding, elements=[canvas, button])


class WorldReader(PictureReader):
    def show(self, snapshot: Snapshot) -> None:
        self.snapshot = snapshot
        self.binding = snapshot.binding


class World:
    def __init__(self) -> None:
        self.events: list[tuple] = []
        self.snapshot = make_snapshot()
        self.reader = WorldReader(self.snapshot)
        self.pixels = WindowPixels(7, Image.new("RGB", (1600, 1200), GRAY), WINDOW)
        self.upcoming: list[Snapshot] = []
        self.label_changes: list[bool] = []

    def advance(self) -> Snapshot:
        if self.upcoming:
            self.snapshot = self.upcoming.pop(0)
        self.reader.show(self.snapshot)

        return self.snapshot

    def label_changed(self) -> bool:
        return self.label_changes.pop(0) if self.label_changes else False


class ObservedRequest(look.PictureRequest):
    def __init__(self, screen: PictureScreen, world: World) -> None:
        super().__init__(screen, PictureBudget())
        self.world = world
        self.taken: list[look.Picture] = []

    def take(self, snapshot: Snapshot, changed=None) -> look.Picture | None:
        picture = super().take(snapshot, changed)
        if picture is not None:
            self.taken.append(picture)
            self.world.events.append(("take", id(picture)))

        return picture

    def ok_to_send(self, snapshot: Snapshot, picture: look.Picture) -> bool:
        accepted = super().ok_to_send(snapshot, picture)
        self.world.events.append(("send", id(picture), accepted))

        return accepted

    def remember_click(self, snapshot: Snapshot, picture: look.Picture, click) -> bool:
        remembered = super().remember_click(snapshot, picture, click)
        self.world.events.append(("remember", click is not None, remembered))

        return remembered

    def for_planner(self, snapshot: Snapshot, picture: look.Picture) -> look.Picture:
        self.world.events.append(("planner_copy", id(picture)))

        return super().for_planner(snapshot, picture)


class MarkPlanner:
    cloud = True
    sees_content = True

    def __init__(self, replies: list[str], world: World) -> None:
        self.replies = list(replies)
        self.world = world
        self.turns: list[dict] = []
        self.last = Call()

    def plan(self, lang, transcript, snapshot, history, notes=None, picture=None, system=None):
        self.world.events.append(("plan", len(self.turns)))
        self.turns.append({"picture": picture, "notes": list(notes or []), "history": list(history)})
        self.last = Call(provider="fake", model="fake", has_picture=picture is not None)
        yield from parse(self.replies.pop(0) if self.replies else "done")


class MarkExecutor:
    dry_run = False
    fallback: str | None = None

    def __init__(self, world: World, outcomes: list[str] | None = None) -> None:
        self.world = world
        self.stop = StopFlag()
        self.outcomes = list(outcomes or [])
        self.after: list = []
        self.lines: list[str] = []

    def run(self, action, snapshot, lang, wait=True) -> Result:
        self.lines.append(action.line())
        status = self.outcomes.pop(0) if self.outcomes else DONE
        if self.after:
            self.after.pop(0)()

        return Result(status, action.line(), fallback=self.fallback)


class MarkSession(Session):
    def __init__(self, world: World, replies: list[str], outcomes: list[str] | None = None) -> None:
        self.world = world
        self.observed: list[look.Picture | None] = []
        self.planner = MarkPlanner(replies, world)
        super().__init__(self.planner, MarkExecutor(world, outcomes), world.reader, max_rounds=6,
                         settle_s=0.0, log=lambda _: None, watch_factory=lambda: None)
        self.picture_request = ObservedRequest(
            PictureScreen(world.reader, look.is_enabled, lambda: world.pixels), world)

    def _read_front(self, heard) -> Snapshot:
        return self.world.advance()

    def _window_only(self) -> Snapshot:
        return self.world.snapshot

    def _front_context(self) -> FrontContext:
        snapshot = self.world.snapshot
        url = snapshot.binding.url if snapshot.binding is not None else None

        snapshot.texts = ["password"] if self.world.label_changed() else []
        return FrontContext(url)

    def _where(self, snapshot, cloud, front=None) -> str:
        return ""

    def _write(self, report: Report) -> None:
        return None

    def _picture_enabled(self) -> bool:
        return True

    def _observe(self, progress, snapshot, picture) -> bool:
        self.observed.append(picture)

        return super()._observe(progress, snapshot, picture)


class PlainProgressSession(MarkSession):
    def _observe(self, progress, snapshot, picture) -> bool:
        self.observed.append(picture)

        return True


def decoded(data_url: str) -> Image.Image:
    encoded = base64.b64decode(data_url.partition(",")[2], validate=True)
    with Image.open(BytesIO(encoded)) as image:
        return image.convert("RGB")


def peak_contrast(image: Image.Image, center: tuple[int, int], radius: int = 15) -> int:
    x, y = center
    return max(abs(channel - GRAY[0])
               for across in range(max(0, x - radius), min(image.width, x + radius + 1))
               for down in range(max(0, y - radius), min(image.height, y + radius + 1))
               for channel in image.getpixel((across, down)))


def has_click_hint(turn: dict) -> bool:
    return any(clickmark.CLICK_HINT in note for note in turn["notes"])


def is_marked(turn: dict) -> bool:
    picture = turn["picture"]
    return bool(picture) and has_click_hint(turn) and peak_contrast(decoded(picture), CLICK) > 80


@pytest.fixture(autouse=True)
def clean_looking(monkeypatch: pytest.MonkeyPatch):
    preferences.reset()
    monkeypatch.setenv("FREEFALL_LOOK", "1")
    monkeypatch.setitem(config(), "look", {"enabled": True, "always": True, "strict": True})
    yield
    preferences.reset()


def test_a_successful_point_action_marks_only_the_next_planner_copy() -> None:
    world = World()
    session = MarkSession(world, ["press #1 300 200", "done"])
    request = session.picture_request

    report = session.handle("draw a box", "en")

    assert report.pictures == 2 and len(session.planner.turns) == 2
    first, second = request.taken
    assert session.planner.turns[0]["picture"] == first.data_url and not is_marked(session.planner.turns[0])
    assert session.planner.turns[1]["picture"] != second.data_url
    assert is_marked(session.planner.turns[1])
    assert not second.is_click_marked
    assert peak_contrast(decoded(second.data_url), CLICK) < 40
    assert second.preview is not None and second.preview.source == second.data_url
    assert session.observed[-1] is second
    assert world.pixels.grabs >= 3 and len(request.taken) == 2
    events = world.events
    assert events.index(("send", id(second), True)) < events.index(("planner_copy", id(second)))
    assert events.index(("planner_copy", id(second))) < events.index(("plan", 1))


@pytest.mark.parametrize(("status", "fallback"), [(FAILED, None), (DONE, "alternate action")])
def test_only_direct_point_actions_leave_a_mark(status: str, fallback: str | None) -> None:
    world = World()
    session = MarkSession(world, ["press #1 300 200", "done"], outcomes=[status])
    session.ex.fallback = fallback

    session.handle("draw a box", "en")

    assert len(session.planner.turns) == 2 and not is_marked(session.planner.turns[1])
    assert world.pixels.grabs >= 3 and len(session.picture_request.taken) == 2


def test_a_subsequent_action_clears_the_click_mark() -> None:
    world = World()
    session = PlainProgressSession(world, ["press #1 300 200\npress #2", "done"])

    session.handle("draw a box", "en")

    assert session.ex.lines == ["press #1 300 200", "press #2"]
    assert len(session.planner.turns) >= 2 and not any(is_marked(turn) for turn in session.planner.turns)
    assert world.pixels.grabs >= len(session.picture_request.taken) + 2


def test_a_cancelled_action_does_not_carry_a_mark_into_the_next_request() -> None:
    world = World()
    session = MarkSession(world, ["press #1 300 200", "done"])
    session.ex.after = [session.ex.stop.set]

    stopped = session.handle("draw a box", "en")
    assert stopped.stopped and session.ex.lines == ["press #1 300 200"]
    session.ex.stop.clear()

    session.handle("draw a box", "en")

    assert len(session.planner.turns) == 2 and not is_marked(session.planner.turns[1])
    assert world.pixels.grabs >= 3 and len(session.picture_request.taken) == 2


def test_text_changes_keep_the_next_click_mark_with_strict_checks_off(monkeypatch) -> None:
    monkeypatch.setitem(config()["look"], "strict", False)
    world = World()
    world.label_changes = [False, True, False]
    session = MarkSession(world, ["press #1 300 200", "look", "done"])

    session.handle("draw a box", "en")

    assert len(session.planner.turns) == 3
    assert is_marked(session.planner.turns[1])
    assert not is_marked(session.planner.turns[2])
    assert world.pixels.grabs >= 4 and len(session.picture_request.taken) == 3


def test_a_mismatching_turn_consumes_the_click_mark() -> None:
    world = World()
    world.upcoming = [make_snapshot(binding=OTHER_BINDING)]
    session = MarkSession(world, ["press #1 300 200", "look", "done"])
    session.ex.after = [lambda: world.upcoming.append(make_snapshot())]

    session.handle("draw a box", "en")

    assert len(session.planner.turns) == 3
    assert not is_marked(session.planner.turns[1])
    assert not is_marked(session.planner.turns[2])
    assert world.pixels.grabs >= 4 and len(session.picture_request.taken) == 3
