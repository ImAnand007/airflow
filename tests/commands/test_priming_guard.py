import threading

from runtime import me
from runtime.axtree import Snapshot
from runtime.live import LiveCommand
from runtime.safety import StopFlag


class Reader:
    def front(self):
        return {"name": "Notes", "path": "", "bundle_id": "com.apple.Notes", "pid": 1}


class Executor:
    def __init__(self):
        self.stop = StopFlag()
        self.dry_run = False
        self.browser = None
        self.last_opened = None


class Router:
    _memory = None


class Session:
    def __init__(self, brain):
        self.brain = brain
        self.reader = Reader()


class Watch:
    pid = 1

    def has_reported(self, mark: int) -> bool:
        return True

    def changed_since(self, mark: int) -> bool:
        return False


class FailingPrimeBrain:
    def __init__(self):
        self.calls = 0

    def prime(self, snapshot) -> None:
        self.calls += 1
        raise RuntimeError("priming failed")


class RecordingBrain:
    def __init__(self):
        self.primed: list[Snapshot] = []
        self.primed_event = threading.Event()

    def prime(self, snapshot: Snapshot) -> None:
        self.primed.append(snapshot)
        self.primed_event.set()


class BlockingBrain:
    def __init__(self):
        self.started = threading.Event()
        self.release = threading.Event()
        self.primed: list[Snapshot] = []

    def prime(self, snapshot: Snapshot) -> None:
        self.started.set()
        self.release.wait(2)
        self.primed.append(snapshot)


class GuardedCommand(LiveCommand):
    def __init__(self, brain, snap: Snapshot):
        session = Session(brain)
        self.snap, self.watch = snap, (Watch(), 4)
        self.window = (object(), 7)
        self.checked = threading.Event()
        super().__init__(session, Executor(), router=Router(), log=lambda *_: None,
                         decide=lambda note: None, vault_factory=lambda: me.Vault(profile_data={}))

    def _read_front(self, menus: bool) -> Snapshot:
        return self.snap

    def _front_window(self):
        return self.window

    def _heard_front(self):
        return self.watch

    def _is_context_current(self, generation: int) -> bool:
        current = super()._is_context_current(generation)
        self.checked.set()
        return current


def snapshot() -> Snapshot:
    return Snapshot(app={"bundle_id": "com.apple.Notes", "name": "Notes", "pid": 1}, window="Bariloche")


def test_speech_started_keeps_the_read_when_selector_priming_fails() -> None:
    brain = FailingPrimeBrain()
    snap = snapshot()
    lc = GuardedCommand(brain, snap)
    try:
        lc.speech_started()

        assert brain.calls == 1
        assert lc.pre_snap is snap
        assert lc.pre_read is not None
        assert lc.pre_read.watch is lc.watch[0]
        assert lc.pre_read.mark == 4
        assert lc.pre_read.pid == 1
        assert lc.pre_read.window == lc.window[0]
        assert lc.pre_read.window_number == 7
        assert lc.pre_names == ("Bariloche",)
        assert lc._selector_lock.acquire(blocking=False)
        lc._selector_lock.release()
    finally:
        lc.close()


def test_speech_started_primes_synchronously_under_the_selector_lock() -> None:
    brain = BlockingBrain()
    snap = snapshot()
    lc = GuardedCommand(brain, snap)
    finished = threading.Event()
    thread = threading.Thread(target=lambda: (lc.speech_started(), finished.set()), daemon=True)
    try:
        try:
            thread.start()
            assert brain.started.wait(2)
            assert not finished.is_set()
            acquired = lc._selector_lock.acquire(blocking=False)
            if acquired:
                lc._selector_lock.release()
            assert not acquired
        finally:
            brain.release.set()
            thread.join(2)
        assert finished.is_set()
        assert brain.primed == [snap]
        assert lc.pre_snap is snap
    finally:
        lc.close()


def test_delayed_priming_is_skipped_when_a_newer_context_starts() -> None:
    brain = RecordingBrain()
    snap = snapshot()
    lc = GuardedCommand(brain, snap)
    try:
        with lc._selector_lock:
            lc._prime_later(snap)
            lc.start()
            lc.checked.clear()
        assert lc.checked.wait(2) or brain.primed_event.is_set()
        assert lc.checked.is_set()
        assert brain.primed == []
    finally:
        lc.close()


def test_delayed_priming_is_skipped_after_the_command_closes() -> None:
    brain = RecordingBrain()
    snap = snapshot()
    lc = GuardedCommand(brain, snap)
    try:
        with lc._selector_lock:
            lc._prime_later(snap)
            lc.close()
            lc.checked.clear()
        assert lc.checked.wait(2) or brain.primed_event.is_set()
        assert lc.checked.is_set()
        assert brain.primed == []
    finally:
        lc.close()
