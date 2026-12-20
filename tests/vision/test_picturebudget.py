from collections.abc import Iterator
from concurrent.futures import Future
from dataclasses import replace
from threading import Event

import pytest
from PIL import Image

from runtime.announcing import Replies
from runtime import look, picturebudget, privacy
from runtime.actions import Action, parse_line
from runtime.axtree import Element, Snapshot
from runtime.binding import Binding
from runtime.fast import config
from runtime.live import LiveCommand
from runtime.longtask import MOST_PICTURES
from runtime.picturebudget import PictureBudget
from runtime.session import FrontContext, Report, Session
from tests.support.vision_capture import PictureReader


@pytest.fixture(autouse=True)
def strict_looking(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pin the shipped privacy gates on: what this file checks is what they refuse."""
    monkeypatch.setitem(config(), "look", {"enabled": True, "always": True, "strict": True})


def test_budget_count_and_remaining() -> None:
    budget = PictureBudget(3)

    for remaining in (2, 1, 0):
        assert budget.count()
        assert budget.remaining == remaining
        assert budget.is_spent == (remaining == 0)

    assert not budget.count()
    assert budget.taken == 3


def test_budget_has_a_floor_and_no_ceiling() -> None:
    assert PictureBudget().remaining == MOST_PICTURES
    assert PictureBudget(100).remaining == 100
    assert not PictureBudget(-1).count()


def _snapshot() -> Snapshot:
    return Snapshot(
        app={"bundle_id": "com.apple.Safari", "pid": 42}, window="Board",
        binding=Binding("window", (0,), "page", "https://example.org/"),
        elements=[Element(1, "AXButton", "button", "Draw")],
    )


def test_safe_to_capture_rejects_no_app() -> None:
    assert not picturebudget.is_safe_to_capture(Snapshot(app={}))


@pytest.mark.parametrize("binding", [None, Binding("window"), Binding("window", (0,), "page"),
                                     Binding("window", (0,), None, "https://example.org/")])
def test_browser_requires_a_document_and_url(binding: Binding | None) -> None:
    assert not picturebudget.is_safe_to_capture(replace(_snapshot(), binding=binding))


@pytest.mark.parametrize("text", ["Password", "Credit card", "Pago", "Contraseña", "Tarjeta", "Crédito",
                                  "4111 1111 1111 1111", "CVV", "private browsing", "Incógnito"])
def test_sensitive_words_and_card_numbers_are_blocked(text: str) -> None:
    snapshot = _snapshot()

    assert privacy.has_sensitive_content(replace(snapshot, window=text))
    assert privacy.has_sensitive_content(replace(snapshot, texts=[text]))
    snapshot.elements[0].value = text
    assert privacy.has_sensitive_content(snapshot)


class Screen:
    def __init__(self, *reads: Snapshot) -> None:
        self.reads = iter(reads)
        self.grabs = 0
        self.enabled = True

    def is_enabled(self) -> bool:
        return self.enabled

    def read(self) -> Snapshot:
        return next(self.reads)

    def grab(self, context: picturebudget.PictureContext) -> tuple[Image.Image, list[float]]:
        self.grabs += 1
        return Image.new("RGB", (80, 80)), [0, 0, 80, 80]


def _unsafe_reads() -> list[Snapshot]:
    snapshot = _snapshot()
    binding = snapshot.binding
    assert binding is not None
    return [
        replace(snapshot, app={"pid": 42}),
        replace(snapshot, app={"pid": 42, "bundle_id": "com.apple.mail"}),
        replace(snapshot, binding=replace(binding, url="https://example.gov/")),
        replace(snapshot, binding=replace(binding, url="https://example.gov./")),
        replace(snapshot, binding=replace(binding, url="https://user@example.gov/")),
        replace(snapshot, elements=[Element(1, "AXTextField", "field", "Draw", secure=True)]),
        replace(snapshot, texts=["Payment"]),
        replace(snapshot, stats={"window": {"truncated": "nodes"}}),
    ]


@pytest.mark.parametrize("unsafe", _unsafe_reads())
def test_private_or_sensitive_windows_are_never_grabbed(unsafe: Snapshot) -> None:
    screen = Screen(unsafe, unsafe)
    request = look.PictureRequest(screen, PictureBudget())

    assert request.take(unsafe) is None
    assert screen.grabs == 0


def _changed_reads() -> list[Snapshot]:
    snapshot = _snapshot()
    binding = snapshot.binding
    assert binding is not None
    return [
        *_unsafe_reads(),
        replace(snapshot, app={**snapshot.app, "pid": 43}),
        replace(snapshot, app={**snapshot.app, "bundle_id": "com.example.app"}),
        replace(snapshot, window="Other"),
        replace(snapshot, binding=replace(binding, window="duplicate")),
        replace(snapshot, binding=replace(binding, page="duplicate")),
        replace(snapshot, binding=replace(binding, path=(1,))),
        replace(snapshot, binding=replace(binding, url="https://example.org/other")),
        replace(snapshot, texts=["Edited"]),
    ]


@pytest.mark.parametrize("changed", _changed_reads())
def test_stale_reads_block_before_and_after_capture_and_before_send(changed: Snapshot) -> None:
    screen = Screen(changed, _snapshot(), changed, _snapshot(), _snapshot(), changed)
    request = look.PictureRequest(screen, PictureBudget())

    assert request.take(_snapshot()) is None
    assert screen.grabs == 0
    assert request.take(_snapshot()) is None
    assert screen.grabs == 1
    picture = request.take(_snapshot())
    assert picture is not None
    assert not request.ok_to_send(_snapshot(), picture)


def test_last_picture_can_be_sent_once_only_by_its_own_request() -> None:
    screen = Screen(*[_snapshot() for _ in range(6)])
    request = look.PictureRequest(screen, PictureBudget(1))
    other = look.PictureRequest(screen, PictureBudget())

    picture = request.take(_snapshot())

    assert picture is not None
    assert not other.ok_to_send(_snapshot(), picture)
    assert request.ok_to_send(_snapshot(), picture)
    assert not request.ok_to_send(_snapshot(), picture)
    assert request.take(_snapshot()) is None
    assert screen.grabs == 1


def test_revoking_consent_blocks_sending_and_further_capture() -> None:
    screen = Screen(_snapshot(), _snapshot(), _snapshot())
    request = look.PictureRequest(screen, PictureBudget())
    picture = request.take(_snapshot())
    assert picture is not None

    screen.enabled = False

    assert not request.ok_to_send(_snapshot(), picture)
    assert request.take(_snapshot()) is None
    assert screen.grabs == 1


class Planner:
    cloud = True
    last = None

    def __init__(self) -> None:
        self.attachments: list[str | None] = []

    def plan(self, language: str, transcript: str, snapshot: Snapshot, history: list[str],
             notes: list[str] | None = None, picture: str | None = None, system: str | None = None) -> Iterator[Action]:
        self.attachments.append(picture)
        yield parse_line("done")


class Hands:
    def __init__(self) -> None:
        self.stop = Event()
        self.dry_run = True


class PlanningSession(Session):
    max_pictures = 2

    def __init__(self) -> None:
        hands = Hands()
        super().__init__(Planner(), hands, reader=None)
        hands.dry_run = False
        self.reports: list[Report] = []

    def _where(self, snap: Snapshot, cloud: bool, front: FrontContext | None = None) -> str:
        return ""

    def _write(self, rep: Report) -> None:
        self.reports.append(rep)


class Watch:
    def changed_since(self, mark: int) -> bool:
        return False


class Command(LiveCommand):
    def __init__(self, screen: Screen) -> None:
        self._closed = False
        self.replies = Replies()
        self.cloud = PlanningSession()
        self.session = PlanningSession()
        self.ex = self.cloud.ex
        self.on_event = None
        self._start_pictures()
        self.picture_request.screen = screen
        self.pre_snap = _snapshot()
        self.session.reader = PictureReader(self.pre_snap)
        taken: Future[look.Picture | None] = Future()
        taken.set_result(self.picture_request.take(self.pre_snap))
        self.pre_sight = taken, (Watch(), 0)


def test_draft_and_session_share_one_budget_including_the_last_turn() -> None:
    screen = Screen(*[_snapshot() for _ in range(7)])
    command = Command(screen)

    list(command._draft_plan("draw", "en", command.pre_snap, by_sight=True))
    report = command.cloud.handle("draw", "en", first_snap=_snapshot())

    assert report.pictures == 1
    assert len(command.cloud.brain.attachments) == 2
    assert all(command.cloud.brain.attachments)
    assert command.session.picture_request is command.cloud.picture_request
    assert command.cloud.picture_request.budget.taken == 2
    assert screen.grabs == 2


@pytest.mark.parametrize("sight", [False, True])
def test_session_never_attaches_a_prepared_picture_after_a_tab_switch(sight: bool) -> None:
    changed = replace(_snapshot(), binding=Binding("window", (0,), "other", "https://example.org/"))
    command = Command(Screen(_snapshot(), _snapshot(), changed))
    picture = command.pre_sight[0].result()
    assert picture is not None

    report = command.cloud.handle("draw", "en", first_snap=command.pre_snap, first_picture=picture, sight=sight)

    assert report.pictures == 0
    assert not any(command.cloud.brain.attachments)


def test_draft_rechecks_on_iteration_even_when_the_watch_reported_no_changes() -> None:
    command = Command(Screen(_snapshot(), _snapshot(), replace(_snapshot(), texts=["Password"])))
    assert command.pre_sight[0].result() is not None

    assert not list(command._draft_plan("draw", "en", command.pre_snap, by_sight=True))
    assert not command.cloud.brain.attachments


def test_draft_suppresses_attachment_when_the_final_revalidation_read_changes() -> None:
    changed = replace(_snapshot(), texts=["Password"])
    command = Command(Screen(_snapshot(), _snapshot(), _snapshot(), changed))
    assert command.pre_sight[0].result() is not None

    assert not list(command._draft_plan("draw", "en", command.pre_snap, by_sight=True))
    assert not command.cloud.brain.attachments


def test_an_unverified_first_picture_never_reaches_the_planner() -> None:
    session = PlanningSession()
    session.picture_request = look.PictureRequest(Screen(), PictureBudget())
    picture = look.Picture("unverified", 1, 80, 80, 0)

    report = session.handle("draw", "en", first_snap=_snapshot(), first_picture=picture)

    assert report.pictures == 0
    assert not any(session.brain.attachments)


def test_a_canvas_change_invalidates_a_picture_even_with_a_matching_tree() -> None:
    changed = Event()
    screen = Screen(_snapshot(), _snapshot(), _snapshot())
    request = look.PictureRequest(screen, PictureBudget())
    picture = request.take(_snapshot(), changed.is_set)
    assert picture is not None

    changed.set()

    assert not request.ok_to_send(_snapshot(), picture)
