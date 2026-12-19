from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from concurrent.futures import Future

import pytest

from runtime import axtree, draftprivacy, localdraft, look, ocrprivacy, preferences, target
from runtime.actions import Action, parse_line
from runtime.axtree import Element, Snapshot
from runtime.binding import Binding
from runtime.fast import BRAIN, Step
from runtime.live import LiveCommand
from runtime.me import Vault
from runtime.picturebudget import PictureBudget
from runtime.revision import DRAFT_CLAUSE
from runtime.session import Report
from tests.support.live_fakes import FakeExecutor, FakeRouter, FakeSession

SAFARI = {"bundle_id": "com.apple.Safari", "name": "Safari", "pid": 7}
NOTES = {"bundle_id": "com.apple.Notes", "name": "Notes", "pid": 7}
PUBLIC_URL = "https://example.org/"
PRIVATE_URL = "https://www.afip.gob.ar/"
TEXT = "press the second button"
TASK = Step(0, "task", BRAIN, None, TEXT)
WINDOW = "window-1"
FRAME = [0.0, 0.0, 1200.0, 700.0]


@pytest.fixture(autouse=True)
def clean_preferences() -> Iterator[None]:
    preferences.reset()
    yield
    preferences.reset()


class FakeReader:
    def __init__(self, app: dict, url: str | None = PUBLIC_URL, *, fails_front: bool = False,
                 fails_url: bool = False) -> None:
        self.app, self.url = dict(app), url
        self.fails_front, self.fails_url = fails_front, fails_url
        self.ax = self

    def front(self) -> dict | None:
        if self.fails_front:
            raise RuntimeError("front unavailable")
        return dict(self.app)

    def _ready(self) -> None:
        if self.fails_url: raise RuntimeError("accessibility unavailable")

    def app_element(self, pid: int) -> int:
        self._ready()
        return pid

    def attr_raw(self, handle: object, name: str) -> object:
        self._ready()
        return WINDOW if name in ("AXFocusedWindow", "AXMainWindow") else None

    def attr(self, handle: object, name: str) -> object:
        self._ready()
        if name in ("AXDocument", "AXURL"): return self.url
        return 1 if name == "AXWindowNumber" else None


class FakeWatch:
    pid, alive, changed = 7, True, False
    def has_reported(self, mark: int) -> bool: return mark > 0
    def changed_since(self, mark: int) -> bool: return self.changed


class FakeCloud(FakeSession):
    sees_content, max_pictures = True, 4
    def __init__(self) -> None:
        super().__init__()
        self.brain, self.first_snaps, self.plan_calls = self, [], []

    def plan(self, lang: str, transcript: str, snap: Snapshot, history: list[str], notes: list[str] | None = None,
             picture: str | None = None, system: str | None = None) -> Iterator[Action]:
        self.plan_calls.append((lang, transcript, picture, system))
        yield parse_line("press #1")

    def handle(self, transcript: str, lang: str, t0: float | None = None, **kwargs: object) -> Report:
        first_snap = kwargs.get("first_snap")
        self.first_snaps.append(first_snap if isinstance(first_snap, Snapshot) else None)
        return super().handle(transcript, lang, t0, **kwargs)


class FakeScreen:
    frame, image = FRAME, object()
    def __init__(self, snapshot: Snapshot) -> None: self.snapshot = snapshot
    def is_enabled(self) -> bool: return True
    def read(self) -> Snapshot | None: return self.snapshot
    def capture(self, context: object) -> FakeScreen: return self
    def is_safe_text(self, captured: object) -> bool: return True


def browser_snapshot(url: str = PUBLIC_URL) -> Snapshot:
    binding = Binding(WINDOW, (), WINDOW, url)
    return Snapshot(app=dict(SAFARI), window="Page", binding=binding, elements=[
        Element(1, "AXImage", "canvas", "drawing surface 1200 wide 700 high", frame=FRAME, in_web=True)])


def make_live(reader: FakeReader, request: pytest.FixtureRequest) -> tuple[LiveCommand, FakeCloud]:
    cloud, session = FakeCloud(), FakeSession()
    session.reader = reader
    lc = LiveCommand(session, FakeExecutor(), router=FakeRouter({}), log=lambda *_: None, cloud=cloud,
                     decide=lambda note: None, vault_factory=lambda: Vault(profile_data={}))
    request.addfinalizer(lc.close)
    return lc, cloud


def wait_until(predicate: Callable[[], bool], timeout: float = 2.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.005)
    return predicate()


def prepare_picture(image: object, frame: list[float], shown: Element, started: float) -> look.Picture:
    return look.Picture("data:image/jpeg;base64,AA==", shown.id, 1200, 700, 0.0)


def prepare_sight(lc: LiveCommand, snapshot: Snapshot) -> look.Picture:
    lc.picture_request = look.PictureRequest(FakeScreen(snapshot), PictureBudget(4), prepare=prepare_picture)
    lc._reset_sight()
    lc.pre_snap = snapshot
    picture = lc.picture_request.take(snapshot)
    assert picture is not None
    future: Future[look.Picture] = Future()
    future.set_result(picture)
    lc.pre_sight = (future, (FakeWatch(), 4))
    return picture


def escalated_command(reader: FakeReader, snapshot: Snapshot,
                      request: pytest.FixtureRequest) -> tuple[LiveCommand, FakeCloud]:
    lc, cloud = make_live(reader, request)
    window = target.window_of(reader, int(snapshot.app["pid"]))
    lc.pre_snap = snapshot
    lc.pre_read = localdraft.record(snapshot, (FakeWatch(), 4), axtree.actions_count(), (window, window))
    lc.drafter.ask(TEXT, "en", snapshot, lambda: iter([parse_line("press #2")]))
    assert wait_until(lambda: lc.drafter.current is not None and lc.drafter.current.is_done)
    lc.draft_ticket = lc.revision.ticket(DRAFT_CLAUSE)
    return lc, cloud


@pytest.mark.parametrize(("url", "bundle", "expected"), [
    (None, "com.apple.Safari", True), ("", "com.apple.Safari", True), (PRIVATE_URL, "com.apple.Safari", True),
    (PUBLIC_URL, "com.apple.Safari", False), (None, "com.apple.Notes", False)])
def test_place_and_snapshot_privacy(url: str | None, bundle: str, expected: bool) -> None:
    assert draftprivacy.is_private_place(url, bundle) is expected

    snapshot = Snapshot(app={"bundle_id": bundle}, binding=Binding("Notes", (), None, url or ""))
    assert draftprivacy.is_private_snapshot(snapshot) is expected
    assert ocrprivacy.is_private_page(snapshot) is expected


@pytest.mark.parametrize(("url", "fails_url", "app", "expected_draft"), [
    (PUBLIC_URL, False, SAFARI, True), (None, False, SAFARI, False), (PUBLIC_URL, True, SAFARI, False),
    (PRIVATE_URL, False, SAFARI, False), (PUBLIC_URL, False, NOTES, False)])
def test_a_sight_draft_leaves_only_for_a_public_unchanged_browser_front(
        url: str | None, fails_url: bool, app: dict, expected_draft: bool,
        request: pytest.FixtureRequest) -> None:
    snapshot = browser_snapshot()
    lc, cloud = make_live(FakeReader(app, url, fails_url=fails_url), request)
    picture = prepare_sight(lc, snapshot)

    actions = [action.line() for action in lc._draft_plan(TEXT, "en", snapshot, by_sight=True)]

    assert actions == (["press #1"] if expected_draft else [])
    assert cloud.plan_calls == ([("en", TEXT, picture.data_url, look.sight_prompt())] if expected_draft else [])


@pytest.mark.parametrize(("url", "fails_url", "fails_front", "front_app", "expected_local", "expected_draft",
                          "expected_calls"), [
    (PUBLIC_URL, False, False, SAFARI, False, True, ()), (None, False, False, SAFARI, True, False, ()),
    (PUBLIC_URL, False, True, SAFARI, True, False, ()), (PRIVATE_URL, False, False, SAFARI, True, False, ()),
    (PUBLIC_URL, False, False, NOTES, False, False, ((TEXT, []),))])
def test_escalation_reuses_a_text_draft_only_on_the_same_public_browser_front(
        url: str | None, fails_url: bool, fails_front: bool, front_app: dict, expected_local: bool,
        expected_draft: bool, expected_calls: tuple[tuple[str, list[str]], ...],
        request: pytest.FixtureRequest) -> None:
    snapshot = browser_snapshot()
    reader = FakeReader(SAFARI, url, fails_front=fails_front, fails_url=fails_url)
    lc, cloud = escalated_command(reader, snapshot, request)
    reader.app = dict(front_app)
    local = Report(lang="en", transcript=TEXT)

    result = lc._escalate(TASK, local, "en", 0.0, [], ())

    assert (result is local) is expected_local
    assert (cloud.planned == [(snapshot, ["press #2"])]) is expected_draft
    assert tuple(cloud.calls) == expected_calls
    assert lc.draft_used is expected_draft
    assert cloud.first_snaps == ([] if expected_local else [snapshot if expected_draft else None])
