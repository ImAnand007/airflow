from __future__ import annotations

from collections.abc import Callable

import pytest

from runtime.focus import FocusRefusal
from tests.support.focus_borrow import (
    FakeClock,
    ManualScheduler,
    Safety,
    SlowTarget,
    SwitchingHands,
    foreground_target,
    front_requests,
    make_scope,
    pinned_reader,
)
from tests.support.focus_fakes import FINDER, MUSIC, NOTES, FakeAX, FakeReader, Hands


class ChangingAX(FakeAX):
    def __init__(self) -> None:
        super().__init__()
        self.on_front = None
        self.on_focused_read: Callable[[], None] | None = None
        self.on_handback_request: Callable[[], None] | None = None

    def set_attr(self, handle: object, name: str, value: object) -> int:
        if name == "AXFrontmost" and handle == f"app{MUSIC['pid']}" and self.on_handback_request is not None:
            self.sets.append((handle, name, value))
            self.on_handback_request()
            return 0

        result = super().set_attr(handle, name, value)
        if name == "AXFrontmost" and self.on_front is not None:
            self.on_front()
        return result

    def attr_raw(self, handle: object, name: str) -> object:
        value = super().attr_raw(handle, name)
        if name == "AXFocusedWindow" and self.on_focused_read is not None:
            self.on_focused_read()
        return value


class WaitingReader(FakeReader):
    def __init__(self, ax: FakeAX, clock: FakeClock, safety: Safety, flag: str) -> None:
        super().__init__(other=MUSIC)
        self.ax = ax
        self.clock = clock
        self.safety = safety
        self.flag = flag

    def pump(self, seconds: float) -> None:
        self.clock.advance(seconds)
        self.ax.front_pid = int(MUSIC["pid"])
        setattr(self.safety, self.flag, True)


def attach_ax(reader: FakeReader, ax: FakeAX) -> FakeAX:
    ax.nodes = reader.ax.nodes
    ax.sets = reader.ax.sets
    ax.AS = reader.ax.AS
    ax.front_pid = reader.ax.front_pid
    reader.ax = ax
    return ax


def test_a_failed_focused_window_read_never_accepts_the_main_window_as_proof() -> None:
    reader, target = pinned_reader()
    reader.ax.nodes[f"app{NOTES['pid']}"].pop("AXFocusedWindow")
    hands, clock = Hands(), FakeClock()
    scope = make_scope(reader, hands, clock, ManualScheduler(clock), Safety())

    with scope.using(target) as decision:
        assert not decision.is_allowed and decision.refusal == FocusRefusal.WINDOW_CHANGED

    assert front_requests(reader) == [] and hands.moves == [] and not scope.is_active


def test_pointer_takeover_during_activation_grants_nothing_and_restores_nothing() -> None:
    reader, target = pinned_reader()
    ax = attach_ax(reader, ChangingAX())
    hands, clock = Hands(), FakeClock()

    def take_over() -> None:
        clock.advance(0.05)
        hands.idle_in_seconds = 0.0

    ax.on_front = take_over
    scope = make_scope(reader, hands, clock, ManualScheduler(clock), Safety())

    with scope.using(target) as decision:
        assert not decision.is_allowed and decision.refusal == FocusRefusal.USER_TAKEOVER

    assert front_requests(reader) == [(f"app{NOTES['pid']}", "AXFrontmost", True)]
    assert hands.moves == [] and not scope.is_active


def test_stop_during_the_final_window_read_refuses_the_first_action() -> None:
    reader, target = pinned_reader()
    ax = attach_ax(reader, ChangingAX())
    hands, clock, safety = Hands(), FakeClock(), Safety()

    def stop_on_final_read() -> None:
        if ax.front_pid == int(NOTES["pid"]):
            safety.stopped = True

    ax.on_focused_read = stop_on_final_read
    scope = make_scope(reader, hands, clock, ManualScheduler(clock), safety)

    with scope.using(target) as decision:
        assert not decision.is_allowed and decision.refusal == FocusRefusal.STOPPED

    assert front_requests(reader) == [(f"app{NOTES['pid']}", "AXFrontmost", True)]
    assert hands.moves == [] and not scope.is_active


def test_a_front_switch_during_the_final_window_read_refuses_the_first_action() -> None:
    reader, target = pinned_reader()
    reader.by_pid[int(FINDER["pid"])] = FINDER
    ax = attach_ax(reader, ChangingAX())
    hands, clock = Hands(), FakeClock()

    def switch_front() -> None:
        if ax.front_pid == int(NOTES["pid"]):
            ax.front_pid = int(FINDER["pid"])

    ax.on_focused_read = switch_front
    scope = make_scope(reader, hands, clock, ManualScheduler(clock), Safety())

    with scope.using(target) as decision:
        assert not decision.is_allowed and decision.refusal == FocusRefusal.ACTIVATION_FAILED

    assert reader.ax.front_pid == int(FINDER["pid"])
    assert front_requests(reader) == [(f"app{NOTES['pid']}", "AXFrontmost", True)]
    assert hands.moves == [] and not scope.is_active


def test_reuse_past_the_idle_limit_reacquires_instead_of_renewing_the_borrow() -> None:
    reader, target = pinned_reader()
    hands, clock = Hands(), FakeClock()
    scope = make_scope(reader, hands, clock, ManualScheduler(clock), Safety())

    with scope.using(target) as first:
        assert first.is_allowed
    clock.advance(0.3)
    with scope.using(target) as second:
        assert second.is_allowed and not second.is_reused

    assert front_requests(reader) == [(f"app{NOTES['pid']}", "AXFrontmost", True),
                                      (f"app{MUSIC['pid']}", "AXFrontmost", True),
                                      (f"app{NOTES['pid']}", "AXFrontmost", True)]


def test_reuse_is_refused_when_validation_crosses_the_total_deadline() -> None:
    reader, target = pinned_reader()
    ax = attach_ax(reader, ChangingAX())
    hands, clock = Hands(), FakeClock()

    def cross_deadline() -> None:
        if ax.front_pid == int(NOTES["pid"]) and clock() >= 101.999 and clock() < 102.0:
            clock.advance(0.002)

    ax.on_focused_read = cross_deadline
    scope = make_scope(reader, hands, clock, ManualScheduler(clock), Safety())

    with scope.using(target) as first:
        assert first.is_allowed
    clock.advance(1.999)
    with scope.using(target) as expired:
        assert not expired.is_allowed and expired.refusal == FocusRefusal.EXPIRED

    assert not scope.is_active and reader.ax.front_pid == int(MUSIC["pid"])


def test_a_nested_use_for_another_target_is_refused_without_releasing_the_outer_borrow() -> None:
    reader, target = pinned_reader()
    other = foreground_target(MUSIC, window="music", number=88)
    hands, clock = Hands(), FakeClock()
    scope = make_scope(reader, hands, clock, ManualScheduler(clock), Safety())

    with scope:
        with scope.using(target) as outer:
            assert outer.is_allowed and scope.is_active
            hands.position = (120.0, 80.0)
            with scope.using(other) as inner:
                assert not inner.is_allowed and inner.refusal == FocusRefusal.WINDOW_CHANGED
            assert scope.is_active and reader.ax.front_pid == int(NOTES["pid"]) and hands.moves == []

    assert reader.ax.front_pid == int(MUSIC["pid"])
    assert front_requests(reader) == [(f"app{NOTES['pid']}", "AXFrontmost", True),
                                      (f"app{MUSIC['pid']}", "AXFrontmost", True)]
    assert hands.moves == [(300.0, 200.0)]


def test_is_active_reports_a_held_borrow_until_it_is_released() -> None:
    reader, target = pinned_reader()
    hands, clock = Hands(), FakeClock()
    scope = make_scope(reader, hands, clock, ManualScheduler(clock), Safety())

    with scope.using(target) as decision:
        assert decision.is_allowed and scope.is_active
    assert scope.is_active
    scope.close()
    assert not scope.is_active


@pytest.mark.parametrize("flag", ["stopped", "uncertain"])
def test_handback_during_a_guard_stops_waiting_and_restores_no_pointer(flag: str) -> None:
    reader, target = pinned_reader()
    ax = attach_ax(reader, ChangingAX())
    hands, clock, safety = Hands(), FakeClock(), Safety()
    ax.on_handback_request = lambda: None
    waiting = WaitingReader(ax, clock, safety, flag)
    waiting.by_pid = reader.by_pid
    scope = make_scope(waiting, hands, clock, ManualScheduler(clock), safety)

    with scope:
        with scope.using(target) as decision:
            assert decision.is_allowed
            hands.position = (120.0, 80.0)

    assert getattr(safety, flag) is True
    assert hands.moves == []


def test_reuse_refuses_when_another_app_takes_the_front_during_window_proof() -> None:
    reader, target = pinned_reader()
    reader.by_pid[int(FINDER["pid"])] = FINDER
    ax = attach_ax(reader, ChangingAX())
    hands, clock = Hands(), FakeClock()
    scope = make_scope(reader, hands, clock, ManualScheduler(clock), Safety())

    with scope:
        with scope.using(target) as first:
            assert first.is_allowed
        hands.position = (120.0, 80.0)

        def switch_front() -> None:
            if ax.front_pid == int(NOTES["pid"]):
                ax.front_pid = int(FINDER["pid"])

        ax.on_focused_read = switch_front
        with scope.using(target) as second:
            assert not second.is_allowed and second.refusal == FocusRefusal.THIRD_APP

    assert reader.ax.front_pid == int(FINDER["pid"])
    assert front_requests(reader) == [(f"app{NOTES['pid']}", "AXFrontmost", True)]
    assert hands.moves == []


def test_activation_never_raises_after_the_handback_app_loses_the_front() -> None:
    reader, target = pinned_reader()
    reader.by_pid[int(FINDER["pid"])] = FINDER
    hands = SwitchingHands(lambda: setattr(reader.ax, "front_pid", int(FINDER["pid"])))
    clock = FakeClock()
    scope = make_scope(reader, hands, clock, ManualScheduler(clock), Safety())

    with scope.using(target) as decision:
        assert not decision.is_allowed and decision.refusal == FocusRefusal.THIRD_APP

    assert reader.ax.front_pid == int(FINDER["pid"])
    assert front_requests(reader) == [] and hands.moves == []


def test_the_total_deadline_starts_before_bringing_the_target_forward() -> None:
    reader, target = pinned_reader()
    hands, clock = Hands(), FakeClock()
    slow_target = SlowTarget(target, clock)
    scope = make_scope(reader, hands, clock, ManualScheduler(clock), Safety())

    with scope.using(slow_target) as decision:
        assert not decision.is_allowed and decision.refusal == FocusRefusal.EXPIRED

    assert not scope.is_active and reader.ax.front_pid == int(MUSIC["pid"])
    assert front_requests(reader) == [(f"app{NOTES['pid']}", "AXFrontmost", True),
                                      (f"app{MUSIC['pid']}", "AXFrontmost", True)]


@pytest.mark.parametrize("focused_node", [
    {"AXWindowNumber": 77},
    {"AXRole": "AXWindow", "AXWindowNumber": 77},
])
def test_an_unreadable_focused_window_role_fails_closed_as_modal(focused_node: dict[str, object]) -> None:
    reader, target = pinned_reader()
    reader.ax.nodes["mystery"] = focused_node
    reader.ax.nodes[f"app{NOTES['pid']}"]["AXFocusedWindow"] = "mystery"
    hands, clock = Hands(), FakeClock()
    scope = make_scope(reader, hands, clock, ManualScheduler(clock), Safety())

    with scope.using(target) as decision:
        assert not decision.is_allowed and decision.refusal == FocusRefusal.MODAL_CHANGE

    assert front_requests(reader) == [] and hands.moves == []
