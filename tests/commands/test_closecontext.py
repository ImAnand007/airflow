import threading
from concurrent.futures import Future

from runtime import localdraft, look, me
from runtime.axtree import Snapshot
from runtime.live import LiveCommand

from tests.support.live_fakes import FakeExecutor, FakeRouter, FakeSession


class Watch:
    def __init__(self, changed: bool = False) -> None:
        self.changed = changed

    def changed_since(self, mark: int) -> bool:
        return self.changed


class PrimeBrain:
    def __init__(self) -> None:
        self.primed: list[Snapshot] = []

    def prime(self, snapshot: Snapshot) -> None:
        self.primed.append(snapshot)


class RecordingCommand(LiveCommand):
    def __init__(self, session: FakeSession, gate: threading.Event | None = None) -> None:
        self.read_snap = Snapshot(app={"bundle_id": "com.apple.Notes", "name": "Notes", "pid": 1}, window="Notes")
        self.reads = 0
        self.entered = threading.Event()
        self.gate = gate
        super().__init__(session, FakeExecutor(), router=FakeRouter({}), log=lambda *_: None,
                         decide=lambda note: None, vault_factory=lambda: me.Vault(profile_data={}))

    def _read_front(self, menus: bool) -> Snapshot:
        self.reads += 1
        self.entered.set()
        if self.gate is not None:
            self.gate.wait(2)
        return self.read_snap

    def _front_url(self) -> str | None:
        return None


def command_with_brain(gate: threading.Event | None = None) -> tuple[RecordingCommand, PrimeBrain]:
    session = FakeSession()
    brain = PrimeBrain()
    session.brain = brain
    return RecordingCommand(session, gate), brain


def test_close_retires_pending_pre_sight_context() -> None:
    lc, _ = command_with_brain()
    snap = lc.read_snap
    pre_read = localdraft.PreRead(None, 1, 2, 1, "Notes", 7)
    pending: Future = Future()
    lc.pre_snap = snap
    lc.pre_names = ("Notes",)
    lc.pre_heard = ((Watch(), 1), 2)
    lc.pre_read = pre_read
    lc.drafted_by_sight = True
    lc._lesson_allowed = True
    lc.pre_sight = (pending, (Watch(), 0))

    lc.close()

    assert lc.pre_snap is None
    assert lc.pre_names == ()
    assert lc.pre_heard == (None, 0)
    assert lc.pre_read is None
    assert lc.drafted_by_sight is False
    assert lc._lesson_allowed is False
    assert lc.pre_sight is None


def test_a_closed_command_rejects_a_late_pre_sight_picture() -> None:
    lc, _ = command_with_brain()
    snap = lc.read_snap
    pending: Future = Future()
    lc.pre_snap = snap
    lc.pre_sight = (pending, (Watch(), 0))
    lc.close()
    picture = look.Picture("data:image/jpeg;base64,AA==", 1, 10, 10, 1.0)

    pending.set_result(picture)

    assert lc.pre_sight is None
    assert lc._seen_ahead() is None
    assert lc._claim_pre_sight(snap, picture) is False
    assert list(lc._draft_plan("press the black cross", "en", snap, by_sight=True)) == []


def test_a_closed_command_does_not_read_or_prime_for_new_speech() -> None:
    lc, brain = command_with_brain()
    events = []
    lc.on_event = lambda kind, data: events.append((kind, data))
    lc.close()

    lc.speech_started()

    assert lc.reads == 0
    assert brain.primed == []
    assert lc.pre_snap is None
    assert lc.pre_names == ()
    assert events == []


def test_close_retires_an_in_flight_speech_read() -> None:
    gate = threading.Event()
    lc, brain = command_with_brain(gate)
    thread = threading.Thread(target=lc.speech_started, daemon=True)
    try:
        thread.start()
        assert lc.entered.wait(2)
        lc.close()
        gate.set()
        thread.join(2)

        assert not thread.is_alive()
        assert brain.primed == []
        assert lc.pre_snap is None
        assert lc.pre_read is None
        assert lc.pre_names == ()
        assert lc.pre_sight is None
    finally:
        gate.set()
        lc.close()


def test_a_closed_command_ignores_late_notifications() -> None:
    lc, _ = command_with_brain()
    events = []
    lc.on_event = lambda kind, data: events.append(kind)
    lc.notify("state", value="idle")

    lc.close()
    lc.notify("action", line="open_app", status="done")
    lc._tell_looked("Notes", False)

    assert events == ["state"]
