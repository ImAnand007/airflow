import threading
import time
from concurrent.futures import Future

import pytest
from PIL import Image

from runtime import target
from runtime.actions import parse_line
from runtime.axtree import Snapshot
from runtime.fast import BRAIN
from runtime.live import LiveCommand
from runtime.planner import Call
from runtime.revision import DRAFT_CLAUSE
from tests.support.live_board import BoardReader, BoardScreen, Watch
from tests.support.live_fakes import FakeExecutor, FakeRouter, FakeSession
from tests.support.vision_pixels import Pixels

TEXT = "press the black cross"
OTHER = "press the blue cross"
TASK = "press share"


def wait_until(predicate, timeout=2.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.005)
    return predicate()


class LateFuture:
    def __init__(self):
        self.entered = threading.Event()
        self.release = threading.Event()
        self.result_value = None

    def done(self):
        return self.result_value is not None

    def result(self, timeout=None):
        self.entered.set()
        if not self.release.wait(timeout):
            raise TimeoutError
        return self.result_value


class RecordingBrain:
    cloud = True
    sees_content = True

    def __init__(self, replies=None):
        self.replies = list(replies or [["done"], ["done"], ["done"]])
        self.calls, self.attachments = [], []
        self.last = Call(provider="fake", model="fake", ms_first_line=10.0)

    def plan(self, lang, transcript, snap, history, notes=None, picture=None, system=None):
        self.calls.append(transcript)
        self.attachments.append(picture)
        self.last = Call(provider="fake", model="fake", ms_first_line=10.0)
        reply = self.replies.pop(0) if self.replies else ["done"]
        for line in reply:
            yield parse_line(line)


class BlockingScreen:
    def __init__(self, snapshot):
        self.snapshot = snapshot
        self.entered = threading.Event()
        self.release = threading.Event()

    def is_enabled(self):
        if not self.entered.is_set():
            self.entered.set()
            assert self.release.wait(2)
        return True

    def read(self):
        return self.snapshot


class SightCommand(LiveCommand):
    settings = {"enabled": False, "sight": True, "quiet_ms": 120, "max_calls": 3}

    def _draft_settings(self):
        return self.settings

    def _only_by_sight(self, step, snap):
        return True

    def _front_url(self):
        return None

    def _private_front(self):
        return False


def make_command(request, brain, table=None):
    default_table = {TEXT: [(0, "other", BRAIN, None, TEXT)], OTHER: [(0, "other", BRAIN, None, OTHER)],
                     TASK: [(0, "other", BRAIN, None, TASK)]}
    router = FakeRouter(table or default_table)
    router.tasks = False
    router.task_like = lambda *a: False
    ex = FakeExecutor()
    local, cloud = FakeSession([]), FakeSession([])
    cloud.brain = brain
    lc = SightCommand(local, ex, router=router, log=lambda *_: None, cloud=cloud, decide=lambda note: None)
    request.addfinalizer(lc.close)
    reader, watch = BoardReader(), Watch(False)
    local.reader = reader
    cloud.reader = reader
    local._listen = lambda snapshot, front=False: (watch, 0)
    cloud._listen = lambda snapshot, front=False: (watch, 0)
    assert target.pin_window(reader) is not None

    pixels = Pixels("Draw")
    pixels.frame = [0.0, 0.0, 1200.0, 800.0]
    pixels.image = Image.new("RGB", (1200, 800))
    screen = BoardScreen(reader, lambda: True, lambda: pixels)
    lc.picture_request.screen = screen
    lc.pre_snap = screen.read()
    picture = lc.picture_request.take(lc.pre_snap)
    assert picture is not None
    taken: Future = Future()
    taken.set_result(picture)
    lc.pre_sight = taken, (watch, 0)

    return lc, pixels, ex, picture


def blocked_claim_command(request, brain):
    lc, _, _, picture = make_command(request, brain)
    screen = BlockingScreen(lc.pre_snap)
    lc.picture_request.screen = screen
    looked = []
    lc.on_event = lambda kind, data: looked.append(data) if kind == "looked" else None
    lc.update(TEXT, "en", quiet_ms=120)
    old_draft = lc.drafter.current
    assert old_draft is not None and screen.entered.wait(2)

    return lc, old_draft, picture, screen, looked


def test_an_old_sight_draft_waiting_for_the_picture_cannot_send_after_replacement(request):
    brain = RecordingBrain([["copy_page"], ["copy_page"], ["copy_page"]])
    lc, _, _, picture = make_command(request, brain)
    late = LateFuture()
    late.result_value = picture
    lc.pre_sight = late, (Watch(False), 0)
    looked = []
    lc.on_event = lambda kind, data: looked.append(data) if kind == "looked" else None

    lc.update(TEXT, "en", quiet_ms=120)
    old_draft = lc.drafter.current
    assert late.entered.wait(2)
    lc.update(OTHER, "en", quiet_ms=120)
    assert lc.drafter.current is not old_draft and old_draft.is_abandoned

    late.release.set()
    assert wait_until(lambda: brain.calls == [OTHER] and lc.drafter.current.is_done)
    assert wait_until(lambda: old_draft.is_closed)

    assert brain.calls == [OTHER] and all(brain.attachments)
    assert len(looked) == 1
    assert lc._pre_sight_claimed is True
    assert lc._claim_pre_sight(lc.pre_snap, picture) is False


def test_a_sight_draft_dropped_while_awaiting_the_picture_never_claims_it(request):
    brain = RecordingBrain()
    lc, _, _, picture = make_command(request, brain)
    late = LateFuture()
    late.result_value = picture
    lc.pre_sight = late, (Watch(False), 0)

    lc.update(TEXT, "en", quiet_ms=120)
    old_draft = lc.drafter.current
    assert old_draft is not None and late.entered.wait(2)
    lc.drafter.drop()
    assert old_draft.is_abandoned

    late.release.set()
    assert wait_until(lambda: old_draft.is_closed)

    assert brain.calls == [] and lc._pre_sight_claimed is False


@pytest.mark.parametrize("change", ["stop", "revision", "pre_snap", "drop"])
def test_a_sight_draft_cancelled_while_awaiting_consent_never_tells_or_calls_the_planner(request, change):
    brain = RecordingBrain()
    lc, old_draft, picture, screen, looked = blocked_claim_command(request, brain)

    if change == "stop":
        lc.ex.stop.set()
    elif change == "revision":
        lc.revision.change(DRAFT_CLAUSE)
    elif change == "pre_snap":
        lc.pre_snap = Snapshot(app=lc.pre_snap.app, window="Other", elements=[])
    else:
        lc.drafter.drop()

    screen.release.set()
    assert wait_until(lambda: old_draft.is_closed)

    assert brain.calls == [] and looked == []
    assert lc._pre_sight_claimed is True
    assert lc._claim_pre_sight(lc.pre_snap, picture) is False


def test_a_sight_draft_replaced_while_awaiting_consent_never_tells_or_calls_the_planner(request):
    brain = RecordingBrain()
    lc, old_draft, picture, screen, looked = blocked_claim_command(request, brain)

    assert lc.drafter.ask(TASK, "en", lc.pre_snap, lambda: iter(()), owner=object())
    assert lc.drafter.current is not old_draft and old_draft.is_abandoned

    screen.release.set()
    assert wait_until(lambda: old_draft.is_closed)

    assert brain.calls == [] and looked == []
    assert lc._pre_sight_claimed is True
    assert lc._claim_pre_sight(lc.pre_snap, picture) is False


def test_closing_a_command_while_a_sight_draft_awaits_consent_never_tells_or_calls_the_planner(request):
    brain = RecordingBrain()
    lc, old_draft, picture, screen, looked = blocked_claim_command(request, brain)

    lc.close()
    screen.release.set()
    assert wait_until(lambda: old_draft.is_closed)

    assert brain.calls == [] and looked == []
    assert lc._claim_pre_sight(lc.pre_snap, picture) is False


@pytest.mark.parametrize("change", ["stop", "revision", "drop"])
def test_a_sight_draft_changed_during_the_looked_notice_never_reaches_the_planner(request, change):
    brain = RecordingBrain()
    lc, _, _, picture = make_command(request, brain)
    seen = []

    def after_looked(kind, data):
        if kind == "looked":
            seen.append(lc.drafter.current)
            if change == "stop":
                lc.ex.stop.set()
            elif change == "revision":
                lc.revision.change(DRAFT_CLAUSE)
            else:
                lc.drafter.drop()

    lc.on_event = after_looked
    lc.update(TEXT, "en", quiet_ms=120)
    assert wait_until(lambda: seen and seen[0] is not None and seen[0].is_closed)

    assert len(seen) == 1 and brain.calls == []
    assert lc._pre_sight_claimed is True
    assert lc._claim_pre_sight(lc.pre_snap, picture) is False


def test_closing_a_command_during_the_looked_notice_never_reaches_the_planner(request):
    brain = RecordingBrain()
    lc, _, _, picture = make_command(request, brain)
    seen = []

    def after_looked(kind, data):
        if kind == "looked":
            seen.append(lc.drafter.current)
            lc.close()

    lc.on_event = after_looked
    lc.update(TEXT, "en", quiet_ms=120)
    assert wait_until(lambda: seen and seen[0] is not None and seen[0].is_closed)

    assert len(seen) == 1 and brain.calls == []
    assert lc._claim_pre_sight(lc.pre_snap, picture) is False
