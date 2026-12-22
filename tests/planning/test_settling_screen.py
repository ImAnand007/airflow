from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

import pytest

from runtime import settling
from runtime.longtask import signature
from runtime.snapshot import Element, Snapshot
from tests.support.settling import StoppableWatch

WAITS = settling.Waits(poll_s=0.01, quiet_s=0.02, watch_quiet_s=0.08, first_s=0.3, maximum_s=0.2)


class Clock:
    def __init__(self) -> None:
        self.seconds = 0.0

    def now(self) -> float:
        return self.seconds

    def pump(self, seconds: float) -> None:
        self.seconds += seconds


def screen(text: str) -> Snapshot:
    return Snapshot(app={"bundle_id": "test", "pid": 1}, window="w", texts=[text])


def reader(*screens: Snapshot) -> Callable[[], Snapshot]:
    queue = list(screens)

    def read() -> Snapshot:
        return queue.pop(0) if len(queue) > 0 else screens[-1]

    return read


def settle(read: Callable[[], Snapshot], before: Snapshot) -> tuple[float, Snapshot | None]:
    clock = Clock()

    return settling.settle_until_stable(read, signature(before), WAITS,
                                        clock=clock.now, pump=clock.pump, stopped=lambda: False)


def test_it_continues_as_soon_as_the_screen_changed_and_then_held_still() -> None:
    before = screen("a")
    spent, last = settle(reader(screen("a"), screen("b"), screen("b"), screen("b")), before)

    assert last is not None and signature(last) != signature(before)
    assert spent < WAITS.maximum_s          # it stopped as soon as the change had held


def test_a_title_that_ticks_does_not_keep_the_screen_from_being_still() -> None:
    ticking = [replace(screen("b"), window=f"w | seconds={second}") for second in range(40)]
    spent, last = settle(reader(screen("a"), *ticking), screen("a"))

    assert last is not None and last.texts == ["b"]
    assert spent < WAITS.maximum_s


def test_it_gives_up_at_the_maximum_when_nothing_changes() -> None:
    before = screen("a")
    spent, _ = settle(reader(screen("a")), before)

    assert spent == pytest.approx(0.2)


def test_it_stops_at_once_when_the_user_has_stopped() -> None:
    clock = Clock()
    spent, _ = settling.settle_until_stable(reader(screen("a")), signature(screen("a")), WAITS,
                                            clock=clock.now, pump=clock.pump, stopped=lambda: True)

    assert spent == 0.0


def test_waits_for_reads_the_configuration_and_falls_back_to_the_defaults() -> None:
    waits = settling.waits_for({}, 0.35)

    assert waits.poll_s == settling.DEFAULT_POLL_IN_SECONDS
    assert waits.quiet_s == settling.DEFAULT_QUIET_IN_SECONDS
    assert waits.maximum_s == 0.35

    given = settling.waits_for({"poll_s": 0.05, "settle_quiet_s": 0.1, "quiet_s": 0.2}, 1.0)

    assert (given.poll_s, given.quiet_s, given.watch_quiet_s) == (0.05, 0.1, 0.2)


def test_a_malformed_interval_does_not_change_the_settle() -> None:
    waits = settling.waits_for({"poll_s": "soon"}, 0.5)

    assert waits.poll_s == settling.DEFAULT_POLL_IN_SECONDS


def test_a_line_after_a_read_back_effect_is_not_waited_for() -> None:
    clock = Clock()
    settle_helper = settling.Settle(WAITS, lambda: screen("b"), clock.pump, lambda: False, clock.now, 0.08, 0.15, 0.08)

    fresh, spent = settle_helper.before_next(screen("a"), None, read_back=True)

    assert signature(fresh) == signature(screen("b")) and spent == 0.0 and clock.seconds == 0.0


class Quiet:
    alive = True

    def settle(self, mark, *, first_s, quiet_s, timeout_s, sleep):
        return "quiet"


def test_a_quiet_app_watch_is_one_read_and_no_pause() -> None:
    clock = Clock()
    settle_helper = settling.Settle(WAITS, lambda: screen("b"), clock.pump, lambda: False, clock.now, 0.08, 0.15, 0.08)

    fresh, spent = settle_helper.before_next(screen("a"), (Quiet(), 7), read_back=False)

    assert signature(fresh) == signature(screen("b")) and spent == 0.0 and clock.seconds == 0.0


class PollingWatch:
    alive = True

    def settle(self, mark, *, first_s, quiet_s, timeout_s, sleep):
        return "silent"


def test_a_stop_during_a_confirmation_poll_prevents_another_read() -> None:
    clock, stopped, reads = Clock(), {"now": False}, []

    def pump(seconds: float) -> None:
        clock.pump(seconds)
        stopped["now"] = True

    def read() -> Snapshot:
        reads.append(Snapshot(app={"bundle_id": "test", "pid": 1}, window="w", texts=["changed"],
                              elements=[Element(1, "AXButton", "button", "changed", handle="changed")]))
        return reads[-1]

    settle_helper = settling.Settle(WAITS, read, pump, lambda: stopped["now"], clock.now, 0.08, 0.15, 0.08)
    fresh, spent = settle_helper.before_next(screen("original"), (PollingWatch(), 7), read_back=False)

    assert fresh.texts == ["changed"] and len(reads) == 1
    assert spent == pytest.approx(0.08)


def test_a_watch_that_accepts_a_stop_is_given_the_stop_check() -> None:
    clock, watch = Clock(), StoppableWatch("quiet", sleeps=(0.02,))
    stopped = lambda: False
    settle_helper = settling.Settle(WAITS, lambda: screen("changed"), clock.pump, stopped, clock.now, 0.08, 0.15, 0.08)

    fresh, spent = settle_helper.before_next(screen("original"), (watch, 7), read_back=False)

    assert fresh.texts == ["changed"] and spent == pytest.approx(0.02)
    assert watch.stop_arguments == [stopped]
