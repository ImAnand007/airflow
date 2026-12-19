import threading

from runtime import localdraft, me
from runtime.axtree import Snapshot
from runtime.fast import BRAIN
from runtime.live import LiveCommand

from tests.support.live_fakes import FakeExecutor, FakeRouter, FakeSession


class PrimeBrain:
    def __init__(self):
        self.primed = []

    def prime(self, snapshot):
        self.primed.append(snapshot)


class RecordingSession(FakeSession):
    def __init__(self, actions=()):
        super().__init__(actions)
        self.first_snaps = []

    def handle(self, transcript, lang, t0=None, history=None, first_snap=None, forbid=(), look=False, permit=None,
               max_rounds=None, first_plan=None, sight=False, first_picture=None):
        self.first_snaps.append(first_snap)
        return super().handle(transcript, lang, t0, history, first_snap, forbid, look, permit, max_rounds,
                              first_plan, sight, first_picture)


class GatedCommand(LiveCommand):
    def __init__(self, session, first, then, gate):
        self.first, self.then = first, then
        self.gate, self.entered, self.reads = gate, threading.Event(), 0
        super().__init__(session, FakeExecutor(), router=FakeRouter({}), log=lambda *_: None,
                         decide=lambda note: None, vault_factory=lambda: me.Vault(profile_data={}))

    def _read_front(self, menus: bool) -> Snapshot:
        self.reads += 1
        if self.reads == 1:
            self.entered.set()
            self.gate.wait(2)
            return self.first

        return self.then


def make(session=None, router=None):
    session = session or RecordingSession()
    session.brain = PrimeBrain()
    return LiveCommand(session, FakeExecutor(), router=router or FakeRouter({}), log=lambda *_: None,
                       decide=lambda note: None, vault_factory=lambda: me.Vault(profile_data={}))


def test_start_clears_the_previous_commands_speculative_state():
    lc = make()
    snap = Snapshot(app={"bundle_id": "com.apple.Notes", "name": "Notes", "pid": 1}, window="Notes")
    pre_read = localdraft.PreRead(None, 1, 2, 1, "Notes", 7)
    lc.pre_snap, lc.pre_names = snap, ("Notes",)
    lc.pre_heard, lc.pre_read = ((object(), 1), 2), pre_read
    lc.drafted_by_sight, lc._lesson_allowed = True, True

    try:
        lc.start()

        assert lc.pre_snap is None
        assert lc.pre_names == ()
        assert lc.pre_heard == (None, 0)
        assert lc.pre_read is None
        assert lc.drafted_by_sight is False
        assert lc._lesson_allowed is False
    finally:
        lc.close()


def test_a_typed_request_does_not_receive_the_previous_commands_read():
    text = "press the button"
    router = FakeRouter({text: [(0, "other", BRAIN, None, text)]})
    session = RecordingSession([{"line": "press #1", "status": "done", "detail": "", "fallback": None, "risk": None,
                                 "ms": 1.0, "t": 1.0}])
    lc = make(session, router)
    lc.pre_snap = Snapshot(app={"bundle_id": "com.apple.Notes", "name": "Notes", "pid": 1}, window="Old")

    try:
        lc.start()
        lc.finish(text, "en")

        assert session.first_snaps and all(snap is None for snap in session.first_snaps)
    finally:
        lc.close()


def test_a_late_speculative_read_does_not_overwrite_a_newer_command_context():
    old = Snapshot(app={"bundle_id": "com.apple.Notes", "name": "Notes", "pid": 1}, window="Old")
    new = Snapshot(app={"bundle_id": "com.apple.Notes", "name": "Notes", "pid": 2}, window="New")
    session = FakeSession()
    brain = PrimeBrain()
    session.brain = brain
    gate = threading.Event()
    lc = GatedCommand(session, old, new, gate)
    reader = threading.Thread(target=lc.speech_started, daemon=True)

    try:
        reader.start()
        assert lc.entered.wait(2)
        started = threading.Event()
        threading.Thread(target=lambda: (lc.start(), started.set()), daemon=True).start()
        assert started.wait(2)
        lc.speech_started()
        gate.set()
        reader.join(2)

        assert not reader.is_alive()
        assert lc.pre_snap is new
        assert lc.pre_read is not None and lc.pre_read.pid == 2
        assert lc.pre_names == lc._grounded_names_of(new)
        assert brain.primed == [new]
    finally:
        gate.set()
        lc.close()
