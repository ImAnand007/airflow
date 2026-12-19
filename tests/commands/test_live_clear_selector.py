from __future__ import annotations

import threading
import time

from runtime import me
from runtime.live import LiveCommand
from tests.commands.test_live import FakeExecutor, FakeRouter, FakeSession


class FakePlans:
    def clear(self) -> int:
        return 0


class RecordingSelector:
    def __init__(self) -> None:
        self.clear_calls = 0

    def clear_history(self) -> None:
        self.clear_calls += 1


class SelectorWithoutHistory:
    pass


class LockedSelector:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.events: list[str] = []
        self.priming = threading.Event()
        self.release = threading.Event()

    def prime(self, snap: object) -> None:
        with self._lock:
            self.events.append("prime started")
            self.priming.set()
            self.release.wait(5)
            self.events.append("prime ended")

    def clear_history(self) -> None:
        self.events.append("clear entered")
        with self._lock:
            self.events.append("cleared")


def make_live(brain: object) -> LiveCommand:
    session = FakeSession()
    session.brain = brain
    return LiveCommand(
        session,
        FakeExecutor(),
        router=FakeRouter({}),
        log=lambda *_: None,
        plans=FakePlans(),
        decide=lambda note: None,
        forget=lambda: 0,
        vault_factory=lambda: me.Vault({}),
    )


def test_clearing_history_clears_the_local_selector_state() -> None:
    selector = RecordingSelector()
    live = make_live(selector)

    entries = live.clear_history()

    assert entries == 0
    assert selector.clear_calls == 1
    live.close()


def test_clearing_history_works_without_a_selector_history_method() -> None:
    live = make_live(SelectorWithoutHistory())

    entries = live.clear_history()

    assert entries == 0
    live.close()


def test_clearing_history_waits_for_selector_priming_to_finish() -> None:
    selector = LockedSelector()
    live = make_live(selector)
    live._prime_later(object())
    assert selector.priming.wait(2)

    cleared = threading.Event()
    thread = threading.Thread(target=lambda: (live.clear_history(), cleared.set()), daemon=True)
    thread.start()

    try:
        time.sleep(0.05)
        assert selector.events == ["prime started"]
    finally:
        selector.release.set()
        thread.join(5)

    live.close()
    assert not thread.is_alive()
    assert cleared.is_set()
    assert selector.events == ["prime started", "prime ended", "clear entered", "cleared"]
