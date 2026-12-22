import threading
from concurrent.futures import Future

from PIL import Image

from runtime import live as live_mod, look, session as session_mod, target
from runtime.actions import parse_line
from runtime.fast import BRAIN
from runtime.live import LiveCommand
from runtime.planner import BrainError, Call
from runtime.session import Session
from tests.support.live_board import BoardReader, BoardScreen, Watch
from tests.support.waiting import wait_until
from tests.support.live_fakes import FakeExecutor, FakeRouter, FakeSession
from tests.support.vision_pixels import Pixels

TEXT = "press the black cross"
OTHER = "press the blue cross"
ACTIVITY = "draw a landscape"


class Pending:
    def __init__(self):
        self.waits = 0

    def done(self):
        """Report that the picture capture is still running."""
        return False

    def result(self, timeout=None):
        """Fail one wait like a capture that did not finish in time."""
        self.waits += 1
        raise TimeoutError


class LateFuture(Future):
    def __init__(self):
        super().__init__()
        self.entered = threading.Event()
        self.release = threading.Event()

    def result(self, timeout=None):
        """Hold the wait until the test explicitly releases the future."""
        self.entered.set()
        if not self.release.wait(timeout):
            raise TimeoutError
        return super().result(timeout=0)


class SightBrain:
    cloud = True
    sees_content = True

    def __init__(self, replies):
        self.replies, self.calls, self.attachments = list(replies), [], []
        self.last = Call(provider="fake", model="fake", ms_first_line=10.0)

    def plan(self, lang, transcript, snap, history, notes=None, picture=None, system=None):
        """Record one planner call and replay its scripted reply."""
        self.calls.append(transcript)
        self.attachments.append(picture)
        self.last = Call(provider="fake", model="fake", ms_first_line=10.0)
        reply = self.replies.pop(0)
        if isinstance(reply, BaseException):
            raise reply
        for line in reply:
            yield parse_line(line)


class BoardSession(Session):
    def __init__(self, brain, executor, reader):
        super().__init__(brain, executor, reader, log=lambda *_: None)
        self.watches = None

    def _where(self, snap, cloud, front=None):
        return ""

    def _write(self, rep):
        pass


def sight_command(monkeypatch, request, brain, table=None):
    """Build a live command over the pinned board with a picture taken during speech."""
    monkeypatch.setenv("FREEFALL_LOOK", "1")
    monkeypatch.setattr(session_mod, "watches", lambda: None)
    draft = {"enabled": False, "sight": True, "quiet_ms": 120, "max_calls": 3}
    monkeypatch.setattr(live_mod, "config", lambda: {"soft_close_ms": 160, "min_word_confidence": 0.85,
                                                     "scroll_search_pages": 0, "draft": draft})
    router = FakeRouter(table or {TEXT: [(0, "other", BRAIN, None, TEXT)]})
    router.tasks = False
    router.task_like = lambda *a: False
    ex = FakeExecutor()
    local = FakeSession([])
    cloud = BoardSession(brain, ex, local.reader)
    lc = LiveCommand(local, ex, router=router, log=lambda *_: None, cloud=cloud, decide=lambda note: None)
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
    screen = BoardScreen(reader, look.is_enabled, lambda: pixels)
    lc.picture_request.screen = screen
    lc.pre_snap = screen.read()
    lc.pre_sight = lc._see_ahead(lc.pre_snap)
    assert lc.pre_sight is not None

    return lc, brain, pixels, ex


def test_no_sight_draft_is_asked_while_the_words_of_a_task_are_still_spoken(monkeypatch, request):
    brain = SightBrain([["copy_page"]])
    lc, _, _, _ = sight_command(monkeypatch, request, brain)
    lc.router.tasks = True

    lc.update(TEXT, "en", quiet_ms=120)

    assert lc.drafter.calls == 0 and lc.drafter.current is None
    assert brain.calls == []


def test_no_sight_draft_is_asked_while_the_words_of_an_activity_are_still_spoken(monkeypatch, request):
    brain = SightBrain([["copy_page"]])
    table = {ACTIVITY: [(0, "other", BRAIN, None, ACTIVITY)]}
    lc, _, _, _ = sight_command(monkeypatch, request, brain, table=table)

    lc.update(ACTIVITY, "en", quiet_ms=120)

    assert lc.drafter.calls == 0 and lc.drafter.current is None
    assert brain.calls == []


def test_no_sight_draft_is_asked_for_a_clause_too_long_to_be_one_step(monkeypatch, request):
    text = "carry the black cross over to the corner next to the red circle"
    brain = SightBrain([["done"]])
    lc, _, _, _ = sight_command(monkeypatch, request, brain, {text: [(0, "other", BRAIN, None, text)]})

    lc.update(text, "en", quiet_ms=120)

    assert lc.drafter.calls == 0 and brain.calls == []


def test_a_failed_sight_draft_does_not_hand_its_consumed_picture_to_the_next_planner_call(monkeypatch, request):
    brain = SightBrain([BrainError("stream failed"), ["copy_page", "done"]])
    lc, _, pixels, ex = sight_command(monkeypatch, request, brain)

    lc.update(TEXT, "en", quiet_ms=120)
    assert wait_until(lambda: len(brain.calls) == 1 and lc.drafter.current.is_done)
    rep = lc.finish(TEXT, "en")

    assert len(brain.calls) == 2 and all(brain.attachments)
    assert ex.ran == ["copy_page"] and rep.error == ""
    assert pixels.grabs >= 3 and lc.picture_request.budget.taken == 2


def test_a_sent_sight_picture_is_not_offered_to_a_later_draft_or_the_fallback(monkeypatch, request):
    brain = SightBrain([["copy_page"], ["copy_page", "done"]])
    table = {TEXT: [(0, "other", BRAIN, None, TEXT)], OTHER: [(0, "other", BRAIN, None, OTHER)]}
    lc, _, pixels, ex = sight_command(monkeypatch, request, brain, table=table)

    lc.update(TEXT, "en", quiet_ms=120)
    assert wait_until(lambda: brain.calls == [TEXT] and lc.drafter.current.is_done)
    lc.update(OTHER, "en", quiet_ms=120)
    assert lc.drafter.calls == 1
    rep = lc.finish(OTHER, "en")

    assert brain.calls == [TEXT, OTHER] and all(brain.attachments)
    assert ex.ran == ["copy_page"] and rep.error == ""
    assert pixels.grabs >= 3


def test_an_expired_sight_wait_is_not_repeated_by_the_fallback(monkeypatch, request):
    brain = SightBrain([["copy_page"]])
    lc, _, _, _ = sight_command(monkeypatch, request, brain)
    pending = Pending()
    lc.pre_sight = pending, (Watch(False), 0)

    assert list(lc._draft_plan(TEXT, "en", lc.pre_snap, by_sight=True)) == []
    assert lc._sight.is_expired is True
    assert lc._seen_ahead() == (lc.pre_snap, None)
    assert pending.waits == 1


def test_an_expired_draft_from_the_previous_command_does_not_expire_the_next_commands_sight(monkeypatch, request):
    brain = SightBrain([["copy_page"]])
    lc, _, _, _ = sight_command(monkeypatch, request, brain)
    late = LateFuture()
    lc.pre_sight = late, (Watch(False), 0)

    lc.update(TEXT, "en", quiet_ms=120)
    old_draft = lc.drafter.current
    assert late.entered.wait(2)
    lc.start()
    assert lc._sight.is_expired is False

    late.release.set()
    assert wait_until(lambda: old_draft.is_closed)

    assert lc._sight.is_expired is False


def test_a_late_picture_from_the_previous_command_cannot_claim_the_next_commands_sight(monkeypatch, request):
    brain = SightBrain([["copy_page"]])
    lc, _, pixels, _ = sight_command(monkeypatch, request, brain)
    old_picture = lc.pre_sight[0].result(timeout=2)
    late = LateFuture()
    lc.pre_sight = late, (Watch(False), 0)

    lc.update(TEXT, "en", quiet_ms=120)
    old_draft = lc.drafter.current
    assert late.entered.wait(2)
    lc.start()

    screen = BoardScreen(lc.session.reader, look.is_enabled, lambda: pixels)
    lc.picture_request.screen = screen
    lc.pre_snap = screen.read()
    lc.pre_sight = lc._see_ahead(lc.pre_snap)
    new_picture = lc.pre_sight[0].result(timeout=2)
    assert new_picture is not None

    late.set_result(old_picture)
    late.release.set()
    assert wait_until(lambda: old_draft.is_closed)

    assert lc._sight.is_claimed is False
    assert brain.calls == []
    assert lc._sight.claim(lc.pre_snap, new_picture) is True


def test_a_draft_does_not_deliver_its_picture_after_the_command_resets_during_the_looked_notice(monkeypatch, request):
    brain = SightBrain([["copy_page"]])
    lc, _, _, _ = sight_command(monkeypatch, request, brain)
    picture = lc.pre_sight[0].result(timeout=2)
    late = LateFuture()
    lc.pre_sight = late, (Watch(False), 0)
    lc.on_event = lambda kind, data: lc.start() if kind == "looked" else None

    lc.update(TEXT, "en", quiet_ms=120)
    old_draft = lc.drafter.current
    assert late.entered.wait(2)
    late.set_result(picture)
    late.release.set()
    assert wait_until(lambda: old_draft.is_closed)

    assert brain.calls == [] and lc._sight.is_claimed is False
