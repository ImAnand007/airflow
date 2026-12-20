from collections.abc import Callable

import pytest

from runtime.listening import listen
from runtime.stopflag import StopFlag
from tests.support.live_audio import Key, Script, Speech

from .test_listening_interrupt import FakeLive


class InterruptedReplay:
    def __init__(self, interrupt: Callable[[], None], correction: bool) -> None:
        self.interrupt = interrupt
        self.correction = correction
        self.calls = 0

    def better(self, chunks: list, text: str, language: str) -> tuple[str, str] | None:
        self.calls += 1
        self.interrupt()
        return ("Open Atlas", "en") if self.correction else None


@pytest.mark.parametrize("interrupt", ["chord", "stop", "reset", "shutdown"])
@pytest.mark.parametrize("correction", [True, False])
def test_cancellation_during_replay_discards_both_versions(interrupt: str, correction: bool) -> None:
    live = FakeLive()
    live.ex.stop = StopFlag()
    key = Key([True, True, False])
    shutdown = False

    def cancel() -> None:
        nonlocal shutdown
        if interrupt == "chord":
            key.cancelled = True
        if interrupt in ("stop", "reset"):
            live.ex.stop.set()
        if interrupt == "reset":
            live.ex.stop.clear()
        shutdown = interrupt == "shutdown"

    second = InterruptedReplay(cancel, correction)
    reports = list(listen([b"x"] * 3, Speech([], "Atlas"), live, "es", activation=key,
                          second=second, should_stop=lambda: shutdown,
                          endpointer_factory=lambda: Script(["start", None, None])))

    assert second.calls == 1
    assert live.finished == [] and reports == []
    assert live.cancelled == 1 and live.pointing.ended == 1


def test_a_transient_shutdown_before_replay_must_not_restore_the_first_decode() -> None:
    live = FakeLive()
    shutdown = iter([False, False, True, False])
    second = InterruptedReplay(lambda: None, True)
    reports = list(listen([b"x"] * 3, Speech([], "Atlas"), live, "es",
                          second=second, should_stop=lambda: next(shutdown, False),
                          endpointer_factory=lambda: Script(["start", None, "end"])))

    assert second.calls == 0
    assert not reports and not live.finished
    assert live.cancelled == 1
