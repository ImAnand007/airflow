from __future__ import annotations

import pytest

from runtime.focus import FocusRefusal
from tests.support.focus_borrow import (
    FakeClock,
    ManualScheduler,
    Safety,
    front_requests,
    make_scope,
    pinned_reader,
)
from tests.support.focus_fakes import MUSIC, NOTES, Hands


def test_four_compatible_foreground_operations_share_one_activation_and_handback() -> None:
    reader, target = pinned_reader()
    hands = Hands()
    clock = FakeClock()
    scheduler = ManualScheduler(clock)
    scope = make_scope(reader, hands, clock, scheduler, Safety())

    with scope:
        decisions = []
        for _ in range(4):
            with scope.using(target) as decision:
                assert decision.is_allowed
                decisions.append(decision)
                hands.position = (120.0, 80.0)
                clock.advance(0.1)

    assert [decision.is_reused for decision in decisions] == [False, True, True, True]
    assert front_requests(reader) == [(f"app{NOTES['pid']}", "AXFrontmost", True),
                                      (f"app{MUSIC['pid']}", "AXFrontmost", True)]
    assert reader.ax.front_pid == MUSIC["pid"]
    assert hands.moves == [(300.0, 200.0)]


def test_idle_focus_is_released_automatically_with_no_further_action() -> None:
    reader, target = pinned_reader()
    hands = Hands()
    clock = FakeClock()
    scheduler = ManualScheduler(clock)
    scope = make_scope(reader, hands, clock, scheduler, Safety())

    with scope.using(target) as decision:
        assert decision.is_allowed
        hands.position = (120.0, 80.0)

    scheduler.advance(0.25)

    assert reader.ax.front_pid == MUSIC["pid"]
    assert hands.moves == [(300.0, 200.0)]


def test_total_two_second_limit_expires_even_while_operations_continue() -> None:
    reader, target = pinned_reader()
    hands = Hands()
    clock = FakeClock()
    scheduler = ManualScheduler(clock)
    scope = make_scope(reader, hands, clock, scheduler, Safety())

    with scope:
        with scope.using(target) as first:
            assert first.is_allowed
            hands.position = (120.0, 80.0)
        for _ in range(19):
            scheduler.advance(0.1)
            with scope.using(target) as decision:
                assert decision.is_allowed and decision.is_reused
        scheduler.advance(0.1)
        with scope.using(target) as expired:
            assert not expired.is_allowed and expired.refusal == FocusRefusal.EXPIRED

    assert front_requests(reader) == [(f"app{NOTES['pid']}", "AXFrontmost", True),
                                      (f"app{MUSIC['pid']}", "AXFrontmost", True)]
    assert reader.ax.front_pid == MUSIC["pid"]
    assert hands.moves == [(300.0, 200.0)]


def test_idle_release_expires_the_sequence_even_before_the_total_limit() -> None:
    reader, target = pinned_reader()
    hands = Hands()
    clock = FakeClock()
    scheduler = ManualScheduler(clock)
    scope = make_scope(reader, hands, clock, scheduler, Safety())

    with scope:
        with scope.using(target) as first:
            assert first.is_allowed
        scheduler.advance(0.25)
        scheduler.advance(0.25)
        with scope.using(target) as second:
            assert not second.is_allowed and second.refusal == FocusRefusal.EXPIRED
        scheduler.advance(1.5)
        with scope.using(target) as expired:
            assert not expired.is_allowed and expired.refusal == FocusRefusal.EXPIRED


def test_nested_operations_reuse_focus_and_outer_close_hands_back_once() -> None:
    reader, target = pinned_reader()
    hands = Hands()
    clock = FakeClock()
    scheduler = ManualScheduler(clock)
    scope = make_scope(reader, hands, clock, scheduler, Safety())

    with scope:
        with scope.using(target) as outer:
            hands.position = (120.0, 80.0)
            with scope.using(target) as inner:
                assert outer.is_allowed and inner.is_allowed and inner.is_reused
            assert reader.ax.front_pid == NOTES["pid"]

    assert reader.ax.front_pid == MUSIC["pid"]
    assert front_requests(reader) == [(f"app{NOTES['pid']}", "AXFrontmost", True),
                                      (f"app{MUSIC['pid']}", "AXFrontmost", True)]
    assert hands.moves == [(300.0, 200.0)]


def test_exceptional_exit_still_hands_the_front_back_once() -> None:
    reader, target = pinned_reader()
    hands = Hands()
    clock = FakeClock()
    scheduler = ManualScheduler(clock)
    scope = make_scope(reader, hands, clock, scheduler, Safety())

    with pytest.raises(RuntimeError):
        with scope:
            with scope.using(target) as decision:
                assert decision.is_allowed
                hands.position = (120.0, 80.0)
                raise RuntimeError("action failed")

    assert reader.ax.front_pid == MUSIC["pid"]
    assert front_requests(reader) == [(f"app{NOTES['pid']}", "AXFrontmost", True),
                                      (f"app{MUSIC['pid']}", "AXFrontmost", True)]
    assert hands.moves == [(300.0, 200.0)]


def test_closing_the_scope_before_a_model_wait_releases_focus_immediately() -> None:
    reader, target = pinned_reader()
    hands = Hands()
    clock = FakeClock()
    scheduler = ManualScheduler(clock)
    scope = make_scope(reader, hands, clock, scheduler, Safety())

    with scope.using(target) as decision:
        assert decision.is_allowed
        hands.position = (120.0, 80.0)
    scope.close()
    front_after_close = reader.ax.front_pid
    scheduler.advance(5.0)

    assert front_after_close == MUSIC["pid"]
    assert reader.ax.front_pid == MUSIC["pid"]
    assert front_requests(reader) == [(f"app{NOTES['pid']}", "AXFrontmost", True),
                                      (f"app{MUSIC['pid']}", "AXFrontmost", True)]
    assert hands.moves == [(300.0, 200.0)]


def test_borrow_refuses_a_different_handback_owner_at_acquisition() -> None:
    from runtime.focus.schema import FocusDependencies, FocusPolicy
    from runtime.focus.scope import FocusScope

    reader, target = pinned_reader()
    clock = FakeClock()
    dependencies = FocusDependencies(reader, Hands(), clock, ManualScheduler(clock), lambda: False, lambda: False)
    policy = FocusPolicy(expected_front_pid=int(MUSIC["pid"]) + 1)
    with FocusScope(dependencies, policy) as scope, scope.using(target) as decision:
        assert decision.refusal == FocusRefusal.USER_TAKEOVER
    assert front_requests(reader) == []
