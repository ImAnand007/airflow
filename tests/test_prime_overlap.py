from __future__ import annotations

import threading
import time
from collections.abc import Callable

from action.mlx_selector import MLXSelector
from runtime import me
from runtime.axtree import Snapshot
from runtime.live import LiveCommand
from runtime.safety import StopFlag
from runtime.voice_preparation import VoicePreparation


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


class GuardedCommand(LiveCommand):
    def __init__(self, brain, snap: Snapshot):
        self.snap, self.watch = snap, (Watch(), 4)
        self.window = (object(), 7)
        self.checked = threading.Event()
        super().__init__(Session(brain), Executor(), router=Router(), log=lambda *_: None,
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


class BackgroundBrain:
    primes_in_background = True

    def __init__(self):
        self.started = threading.Event()
        self.release = threading.Event()
        self.finished = threading.Event()
        self.cleared = threading.Event()
        self.primed: list[Snapshot] = []

    def prime(self, snap: Snapshot) -> None:
        self.started.set()
        self.release.wait(5)
        self.primed.append(snap)
        self.finished.set()

    def clear_history(self) -> None:
        self.cleared.set()


class CoalescingBrain:
    primes_in_background = True

    def __init__(self):
        self.started = threading.Event()
        self.release = threading.Event()
        self.done = threading.Event()
        self.primed: list[Snapshot] = []
        self._guard = threading.Lock()
        self._is_blocking = False

    def prime(self, snap: Snapshot) -> None:
        with self._guard:
            is_first = not self._is_blocking
            self._is_blocking = True
        if is_first:
            self.started.set()
            self.release.wait(5)
        self.primed.append(snap)
        if len(self.primed) >= 2:
            self.done.set()


class RecordingBackgroundBrain:
    primes_in_background = True

    def __init__(self):
        self.primed: list[Snapshot] = []

    def prime(self, snap: Snapshot) -> None:
        self.primed.append(snap)


def snapshot(window: str = "Bariloche") -> Snapshot:
    return Snapshot(app={"bundle_id": "com.apple.Notes", "name": "Notes", "pid": 1}, window=window)


def test_only_the_local_selector_declares_background_priming() -> None:
    assert MLXSelector.primes_in_background is True


def test_speech_started_returns_before_background_priming_finishes() -> None:
    brain = BackgroundBrain()
    snap = snapshot()
    lc = GuardedCommand(brain, snap)
    returned = threading.Event()
    thread = threading.Thread(target=lambda: (lc.speech_started(), returned.set()), daemon=True)
    try:
        thread.start()
        assert returned.wait(1)
        assert brain.started.wait(2)
        assert not brain.finished.is_set()
        assert lc.pre_snap is snap
        assert lc.pre_read is not None and lc.pre_read.window_number == 7
        assert lc.pre_names == ("Bariloche",)
        acquired = lc._selector_lock.acquire(blocking=False)
        if acquired:
            lc._selector_lock.release()
        assert not acquired
        brain.release.set()
        assert brain.finished.wait(2)
        assert brain.primed == [snap]
        thread.join(2)
        assert not thread.is_alive()
    finally:
        brain.release.set()
        thread.join(2)
        lc.close()


def test_background_priming_coalesces_to_the_latest_pending_screen() -> None:
    brain = CoalescingBrain()
    lc = GuardedCommand(brain, snapshot())
    first, second, third = snapshot("One"), snapshot("Two"), snapshot("Three")
    try:
        lc._prime_later(first)
        assert brain.started.wait(2)
        lc._prime_later(second)
        lc._prime_later(third)
        brain.release.set()
        assert brain.done.wait(2)
        assert brain.primed == [first, third]
    finally:
        brain.release.set()
        lc.close()


def test_context_change_skips_a_queued_background_prime() -> None:
    brain = RecordingBackgroundBrain()
    lc = GuardedCommand(brain, snapshot())
    try:
        with lc._selector_lock:
            lc._prime_later(snapshot("Old"))
            lc.start()
            lc.checked.clear()
        assert lc.checked.wait(2)
        assert brain.primed == []
    finally:
        lc.close()


def test_clear_history_drops_a_queued_background_prime() -> None:
    brain = BackgroundBrain()
    lc = GuardedCommand(brain, snapshot())
    first, queued = snapshot(), snapshot("Queued")
    thread = threading.Thread(target=lc.clear_history, daemon=True)
    try:
        lc._prime_later(first)
        assert brain.started.wait(2)
        lc._prime_later(queued)
        assert lc._preparation._pending is not None
        thread.start()
        deadline = time.monotonic() + 2
        while lc._preparation._pending is not None and time.monotonic() < deadline:
            time.sleep(0.005)
        assert lc._preparation._pending is None
        brain.release.set()
        assert brain.finished.wait(2)
        thread.join(2)
        assert brain.cleared.is_set()
        assert brain.primed == [first]
    finally:
        brain.release.set()
        thread.join(2)
        lc.close()


def test_cancel_does_not_wait_for_a_blocked_background_prime() -> None:
    brain = BackgroundBrain()
    lc = GuardedCommand(brain, snapshot())
    first, pending = snapshot(), snapshot("Pending")
    try:
        lc._prime_later(first)
        assert brain.started.wait(2)
        lc._prime_later(pending)
        lc.cancel()
        assert lc._preparation._pending is None
        assert not brain.finished.is_set()
        brain.release.set()
        assert brain.finished.wait(2)
        assert brain.primed == [first]
    finally:
        brain.release.set()
        lc.close()


def test_close_does_not_wait_for_a_blocked_background_prime() -> None:
    brain = BackgroundBrain()
    lc = GuardedCommand(brain, snapshot())
    first, pending = snapshot(), snapshot("Pending")
    thread = threading.Thread(target=lc.close, daemon=True)
    try:
        lc._prime_later(first)
        assert brain.started.wait(2)
        lc._prime_later(pending)
        thread.start()
        thread.join(1)
        assert not thread.is_alive()
        assert not brain.finished.is_set()
        brain.release.set()
        assert brain.finished.wait(2)
        lc._preparation._worker.join(2)
        assert brain.primed == [first]
    finally:
        brain.release.set()
        thread.join(2)
        lc.close()


def test_voice_preparation_runs_on_a_single_daemon_worker() -> None:
    worker_ids: set[int] = set()
    started = threading.Event()
    release = threading.Event()
    done = threading.Event()
    calls: list[tuple[Snapshot, int, int]] = []

    def run(prime: Callable[[Snapshot], object], snap: Snapshot, generation: int, clear_epoch: int) -> None:
        worker_ids.add(threading.get_ident())
        calls.append((snap, generation, clear_epoch))
        if len(calls) == 1:
            started.set()
            release.wait(2)
        else:
            done.set()

    def prime(snap: Snapshot) -> None:
        return None

    preparation = VoicePreparation(run)
    first, second, latest = snapshot("One"), snapshot("Two"), snapshot("Three")
    try:
        preparation.schedule(prime, first, 1)
        assert started.wait(2)
        preparation.schedule(prime, second, 1)
        preparation.schedule(prime, latest, 1)
        release.set()
        assert done.wait(2)
        assert calls == [(first, 1, 0), (latest, 1, 0)]
        assert len(worker_ids) == 1
    finally:
        release.set()
        preparation.close()
