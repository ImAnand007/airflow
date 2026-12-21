from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from runtime.focus import FocusDependencies, FocusPolicy, FocusScope
from runtime.target import Target
from tests.support.focus_fakes import MUSIC, NOTES, FakeReader, Hands


class FakeClock:
    def __init__(self, now_in_seconds: float = 100.0) -> None:
        self.now_in_seconds = now_in_seconds

    def __call__(self) -> float:
        return self.now_in_seconds

    def advance(self, seconds: float) -> None:
        self.now_in_seconds = round(self.now_in_seconds + seconds, 9)


@dataclass
class ScheduledTimer:
    handle: int
    due_in_seconds: float
    callback: Callable[[], None]


class ManualScheduler:
    def __init__(self, clock: FakeClock) -> None:
        self.clock = clock
        self.timers: list[ScheduledTimer] = []
        self._next_handle = 1

    def schedule(self, delay_in_seconds: float, callback: Callable[[], None]) -> int:
        handle = self._next_handle
        self._next_handle += 1
        self.timers.append(ScheduledTimer(handle, self.clock() + max(0.0, delay_in_seconds), callback))
        return handle

    def cancel(self, handle: object) -> None:
        self.timers = [timer for timer in self.timers if timer.handle != handle]

    def advance(self, seconds: float) -> None:
        self.clock.advance(seconds)
        self.fire_due()

    def fire_due(self) -> None:
        while True:
            due = [timer for timer in self.timers if timer.due_in_seconds <= self.clock()]
            if not due:
                return
            timer = min(due, key=lambda candidate: candidate.due_in_seconds)
            self.timers.remove(timer)
            timer.callback()


class Safety:
    def __init__(self) -> None:
        self.stopped = False
        self.uncertain = False


def foreground_target(record: dict = NOTES, window: str = "win", number: int = 77) -> Target:
    return Target(pid=int(record["pid"]), bundle_id=str(record["bundle_id"]), path=str(record["path"]),
                  name=str(record["name"]), window=window, window_number=number)


def pinned_reader(record: dict = NOTES, other: dict = MUSIC, window: str = "win",
                  number: int = 77) -> tuple[FakeReader, Target]:
    reader = FakeReader(other=other)
    reader.by_pid[int(record["pid"])] = record
    reader.ax.nodes[f"app{record['pid']}"] = {
        "AXRole": "AXApplication", "AXFocusedWindow": window, "AXMainWindow": window}
    reader.ax.nodes[window] = {"AXRole": "AXWindow", "AXSubrole": "AXStandardWindow",
                               "AXWindowNumber": number}
    return reader, foreground_target(record, window, number)


def make_scope(reader: FakeReader, hands: Hands, clock: FakeClock, scheduler: ManualScheduler,
               safety: Safety) -> FocusScope:
    dependencies = FocusDependencies(reader=reader, pointer=hands, clock=clock, scheduler=scheduler,
                                     should_stop=lambda: safety.stopped,
                                     is_input_uncertain=lambda: safety.uncertain)
    return FocusScope(dependencies, FocusPolicy())


def front_requests(reader: FakeReader) -> list[tuple[object, str, object]]:
    return [change for change in reader.ax.sets if change[1] == "AXFrontmost"]


class SwitchingHands(Hands):
    def __init__(self, switch: Callable[[], None]) -> None:
        super().__init__()
        self.switch = switch

    def pointer_position(self) -> tuple[float, float]:
        self.switch()
        return super().pointer_position()


class SlowTarget:
    def __init__(self, target: Target, clock: FakeClock) -> None:
        self.pid = target.pid
        self.window = target.window
        self.window_number = target.window_number
        self.clock = clock

    def bring_forward(self, reader: FakeReader, timeout: float = 1.0, *, can_activate=None) -> bool:
        reader.ax.set_attr(reader.ax.app_element(self.pid), "AXFrontmost", True)
        self.clock.advance(2.05)
        return True
