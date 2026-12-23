from collections.abc import Iterator

import pytest
from PIL import Image

from runtime import axtree, fast, live as live_mod, look, session as session_mod, speakahead, target
from runtime.actions import Action, parse_line
from runtime.axtree import Element, Snapshot
from runtime.fast import BRAIN
from runtime.live import LiveCommand
from runtime.picturescreen import PictureScreen
from runtime.planner import Call
from runtime.session import Session
from tests.support.live_board import BOARD, BOARD_APP, READ_MARK, BoardReader, Watch, arm_pre_read
from tests.support.live_fakes import FakeExecutor, FakeRouter, FakeSession
from tests.support.vision_pixels import Pixels

TEXT = "book a table for four on friday"
LONGER = "book a table for four on friday under lucia"
CLAUSE = "label the message as billing"
CALL_COST = 0.001


def form_page() -> Snapshot:
    names = ("Four", "Friday", "Saturday", "Eight", "Nine", "Reserve", "Cancel", "Help")
    snapshot = Snapshot(app=BOARD_APP.copy(), window="Reservations", elements=[
        Element(number, "AXButton", "button", name, frame=[10.0, 100.0 + 40 * number, 90.0, 30.0], in_web=True)
        for number, name in enumerate(names, 1)])
    snapshot.binding = BOARD

    return snapshot


class FormScreen(PictureScreen):
    def read(self) -> Snapshot:
        """Supply a fresh read of the same form for each check of a picture."""
        return form_page()


class CountingWatch(Watch):
    def __init__(self) -> None:
        super().__init__(False)
        self.count = READ_MARK

    def changed_since(self, mark: int) -> bool:
        """Whether the app reported a change after this mark."""
        return self.count > mark


class PaidBrain:
    cloud = True
    sees_content = True

    def __init__(self, *replies: tuple[str, ...]) -> None:
        self.replies, self.requests = list(replies), []
        self.failures: list[Exception] = []
        self.last = Call(provider="fake", model="fake")

    def plan(self, lang: str, transcript: str, snap: Snapshot, history: list[str], notes: list[str] | None = None,
             picture: str | None = None) -> Iterator[Action]:
        """Record the request, charge it and give the next scripted reply."""
        self.requests.append((lang, transcript, [element.id for element in snap.elements], list(history),
                              list(notes or []), picture))
        self.last = Call(provider="fake", model="fake", ms_first_line=10.0, cost_usd=CALL_COST)
        if self.failures:
            raise self.failures.pop()
        for line in self.replies.pop(0) if self.replies else ("done",):
            yield parse_line(line)


class FormSession(Session):
    def _read_front(self, heard: object) -> Snapshot:
        return form_page()

    def _write(self, rep: object) -> None:
        pass


def form_command(monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest, brain: PaidBrain,
                 **draft: object) -> tuple[LiveCommand, FakeExecutor, CountingWatch]:
    """A live command over a form with named controls, with its read and picture taken when speech began."""
    monkeypatch.setenv("AIRFLOW_LOOK", "1")
    monkeypatch.setenv("AIRFLOW_WORLD", "0")
    monkeypatch.setattr(session_mod, "watches", lambda: None)
    monkeypatch.setattr(axtree, "capture", lambda *_, **__: form_page())
    settings = dict(fast.config()["draft"], first_turn=True) | draft
    monkeypatch.setattr(live_mod, "config", lambda: {"soft_close_ms": 160, "min_word_confidence": 0.85,
                                                     "scroll_search_pages": 0, "draft": settings})
    monkeypatch.setattr(speakahead, "config", lambda: {"draft": settings})
    router = FakeRouter({TEXT: [(0, "task", BRAIN, None, TEXT)], LONGER: [(0, "task", BRAIN, None, LONGER)],
                         CLAUSE: [(0, "none", BRAIN, None, CLAUSE)]})
    router.tasks = True
    executor, local = FakeExecutor(), FakeSession([])
    cloud = FormSession(brain, executor, local.reader, log=lambda *_: None)
    command = LiveCommand(local, executor, router=router, log=lambda *_: None, cloud=cloud, decide=lambda note: None)
    command.deliberate = True
    request.addfinalizer(command.close)

    return command, executor, _begin_speech(command, cloud)


def _begin_speech(command: LiveCommand, cloud: Session) -> CountingWatch:
    reader, watch = BoardReader(), CountingWatch()
    cloud.reader = reader
    command.session._listen = cloud._listen = lambda snapshot, front=False: (watch, watch.count)
    assert target.pin_window(reader) is not None

    pixels = Pixels("Reservations")
    pixels.frame, pixels.image = [0.0, 0.0, 1200.0, 800.0], Image.new("RGB", (1200, 800))
    command.picture_request.screen = FormScreen(reader, look.is_enabled, lambda: pixels)
    snapshot = form_page()
    arm_pre_read(command, snapshot, reader, watch)
    command.pre_sight = command._see_ahead(snapshot)
    assert command.pre_sight is not None

    return watch
