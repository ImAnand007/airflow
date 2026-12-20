from __future__ import annotations

import pytest

from runtime.longtask import AutomaticTurns, Budget
from runtime.snapshot import Snapshot
from tests.planning.test_readback import Lagging


class Notification:
    alive = True
    pid = 3
    fails = False
    arrives = 0.04

    def __init__(self, session: NotifiedSession) -> None:
        self.session = session

    def changed_since(self, mark: int) -> bool:
        assert mark == 17
        if self.fails:
            raise RuntimeError("observer lost")

        return sum(self.session.reader.pumped) >= self.arrives


class NotifiedSession(Lagging):
    visible_at = 0.04

    def __init__(self) -> None:
        super().__init__(1)
        self.watch = Notification(self)

    def _listen(self, snap: Snapshot | None, front: bool = False) -> tuple[Notification, int]:
        return self.watch, 17

    def _read_front(self, heard: object) -> Snapshot:
        screen = super()._read_front(heard)
        ready = sum(self.reader.pumped) >= self.visible_at
        screen.texts = [f"Counter: {int(ready)}", f"Other: {self.uncached}"]
        return screen


@pytest.mark.parametrize("delay", [0.01, 0.04, 0.09])
def test_a_notification_can_shorten_a_confirmed_readback(delay: float) -> None:
    session = NotifiedSession()
    session.visible_at = session.watch.arrives = delay

    report = session.handle("Press until the counter reaches 1", "en", max_rounds=AutomaticTurns(16))

    assert report.finished and session.uncached == 1 and len(session.ex.ran) == 1
    assert delay <= sum(session.reader.pumped) <= delay + 0.011


def test_an_unrelated_notification_requires_the_final_read_before_repeating() -> None:
    session = NotifiedSession()
    session.visible_at = 0.12

    report = session.handle("Press until the counter reaches 1", "en", max_rounds=AutomaticTurns(16))

    assert report.finished and session.uncached == 2 and len(session.ex.ran) == 1
    assert sum(session.reader.pumped) == pytest.approx(session.chain_confirm_s)


@pytest.mark.parametrize("reason", ["fails", "deaf", "other", "silent"])
def test_unreliable_watches_fall_back_to_one_final_read(reason: str) -> None:
    session = NotifiedSession()
    session.watch.alive = reason != "deaf"
    session.watch.fails = reason == "fails"
    session.watch.pid = 42 if reason == "other" else 3
    session.watch.arrives = 1.0 if reason == "silent" else 0.04

    report = session.handle("Press until the counter reaches 1", "en", max_rounds=AutomaticTurns(16))

    assert report.finished and session.uncached == 1 and len(session.ex.ran) == 1
    assert sum(session.reader.pumped) == pytest.approx(session.chain_confirm_s)


def test_a_stop_during_the_notification_wait_does_not_read_or_press_again() -> None:
    session = NotifiedSession()

    class Interrupt:
        pumped: list[float]

        def __init__(self) -> None:
            self.pumped = []

        def pump(self, seconds: float) -> None:
            self.pumped.append(seconds)
            if seconds > 0:
                session.ex.stop.set()

    session.reader = Interrupt()
    report = session.handle("Press until the counter reaches 1", "en", max_rounds=AutomaticTurns(16))

    assert report.stopped and not report.finished
    assert session.uncached == 0 and len(session.ex.ran) == 1
    assert sum(session.reader.pumped) <= 0.011


@pytest.mark.parametrize("notice", [0.01, 0.2, 1.0])
def test_a_late_counter_gets_the_remainder_of_one_wait(notice: float) -> None:
    class ShortWait(NotifiedSession):
        def _budget(self, rounds: int) -> Budget:
            budget = super()._budget(rounds)
            budget.limits = dict(budget.limits, wait_s=0.25)
            return budget

    session = ShortWait()
    session.visible_at = 0.2
    session.watch.arrives = notice

    report = session.handle("Press until the counter reaches 1", "en", max_rounds=AutomaticTurns(16))

    assert report.finished and len(session.ex.ran) == 1 and len(session.brain.turns) == 1
    assert 0.2 <= sum(session.reader.pumped) <= 0.251
    if notice == 0.2:
        assert sum(session.reader.pumped) <= 0.211
