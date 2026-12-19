import time
from collections.abc import Iterator

import pytest

from runtime import host
from runtime.actions import Action
from runtime.axtree import Snapshot
from runtime.executor import Result
from runtime.fast import BRAIN, Step, config
from runtime.live import LiveCommand
from tests.support.axfakes import CountingAX, FakeReader
from tests.support.live_fakes import FakeExecutor, FakeRouter, FakeSession

APP = {"name": "Music", "bundle_id": "com.apple.Music", "pid": 42, "path": "/System/Applications/Music.app"}


class MusicReader(FakeReader):
    def front(self) -> dict:
        return dict(APP)


class RecordingInput:
    def __init__(self) -> None:
        self.clicks: list[tuple[float, float, int]] = []

    def click(self, x: float, y: float, count: int = 1, should_stop=None) -> None:
        self.clicks.append((x, y, count))


class RecordingHost:
    def __init__(self) -> None:
        self.input = RecordingInput()


class StoppingExecutor(FakeExecutor):
    def run(self, action: Action, snap: Snapshot | None, lang: str, wait: bool = True) -> Result:
        result = super().run(action, snap, lang, wait)
        self.stop.set()
        return result


@pytest.fixture
def pointer_events(monkeypatch: pytest.MonkeyPatch) -> Iterator[RecordingInput]:
    monkeypatch.setitem(config(), "result_wait_s", 0.0)
    fake = RecordingHost()
    host.set_host(fake)
    yield fake.input
    host.set_host(None)


def screen_nodes() -> dict[str, dict]:
    return {
        "app": {"AXFocusedWindow": "window", "AXMenuBar": None},
        "window": {"AXRole": "AXWindow", "AXSubrole": "AXStandardWindow", "AXTitle": "Music",
                   "AXFrame": [0, 0, 400, 300], "AXChildren": ["row"]},
        "row": {"AXRole": "AXRow", "AXTitle": "Song one", "AXFrame": [0, 0, 200, 20]},
    }


def open_first(intent: str = "open") -> Step:
    return Step(0, intent, BRAIN, None, "open the first one", ordinal=1)


def command(dry_run: bool = False, executor: FakeExecutor | None = None) -> tuple[LiveCommand, FakeExecutor]:
    session = FakeSession()
    session.reader = MusicReader(CountingAX(screen_nodes()))
    ex = executor if executor is not None else FakeExecutor(dry_run=dry_run)
    lc = LiveCommand(session, ex, router=FakeRouter({}), log=lambda *_: None)
    return lc, ex


def test_opening_a_row_in_a_dry_run_sends_no_pointer_events(pointer_events: RecordingInput) -> None:
    lc, ex = command(dry_run=True)

    lc._nth_result(open_first(), "en", time.perf_counter())

    assert ex.ran == ["open #1"] and pointer_events.clicks == []
    lc.close()


def test_opening_a_row_after_stop_sends_no_pointer_events(pointer_events: RecordingInput) -> None:
    lc, ex = command(executor=StoppingExecutor())

    lc._nth_result(open_first(), "en", time.perf_counter())

    assert ex.ran == ["open #1"] and pointer_events.clicks == []
    lc.close()


def test_another_intent_on_a_row_still_presses_it(pointer_events: RecordingInput) -> None:
    lc, ex = command()

    lc._nth_result(open_first("other"), "en", time.perf_counter())

    assert ex.ran == ["press #1"] and pointer_events.clicks == []
    lc.close()
