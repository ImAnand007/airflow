from runtime.longtask import signature
from runtime.settling import Waits, settle_until_stable
from runtime.snapshot import Snapshot

WAITS = Waits(poll_s=0.01, quiet_s=0.03, watch_quiet_s=0.08, first_s=0.3, maximum_s=0.2)


class Window:
    def __init__(self) -> None:
        self.time = 0.0
        self.reads: list[float] = []
        self.waits: list[float] = []
        self.changes = [0.0]
        self.stop_at = 1.0

    def read(self) -> Snapshot:
        self.reads.append(self.time)
        value = sum(self.time >= at for at in self.changes)
        return _screen(value)

    def pump(self, seconds: float) -> None:
        self.waits.append(seconds)
        self.time += seconds

    def settle(self) -> Snapshot | None:
        _, last = settle_until_stable(self.read, signature(_screen(0)), WAITS,
                                      clock=lambda: self.time, pump=self.pump,
                                      stopped=lambda: self.time >= self.stop_at)
        return last


def _screen(value: int) -> Snapshot:
    return Snapshot(app={"pid": 1, "bundle_id": "test"}, window="same", texts=[str(value)])


def test_stable_change_needs_one_new_read_and_one_confirmation() -> None:
    window = Window()
    assert window.settle().texts == ["1"]
    assert window.reads == [0.0, WAITS.quiet_s]
    assert max(window.waits) <= WAITS.poll_s


def test_another_change_restarts_the_confirmation_interval() -> None:
    window = Window()
    window.changes.append(0.015)
    assert window.settle().texts == ["2"]
    assert len(window.reads) == 3
    assert window.reads[-1] >= window.reads[-2] + WAITS.quiet_s


def test_a_stop_during_quiet_does_not_wait_for_confirmation() -> None:
    window = Window()
    window.stop_at = WAITS.poll_s
    window.settle()
    assert window.reads == [0.0]
    assert window.time == WAITS.poll_s
