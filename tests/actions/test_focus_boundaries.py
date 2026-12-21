from runtime.focus import FocusRefusal
from tests.support.focus_borrow import FakeClock, ManualScheduler, Safety, make_scope, pinned_reader
from tests.support.focus_fakes import MUSIC, NOTES, Hands


def test_nested_expiry_cannot_hand_back_during_outer_dispatch() -> None:
    reader, target = pinned_reader()
    clock = FakeClock()
    scope = make_scope(reader, Hands(), clock, ManualScheduler(clock), Safety())
    with scope.using(target) as decision:
        assert decision.is_allowed
        clock.advance(2.1)
        with scope.using(target) as nested:
            assert nested.refusal == FocusRefusal.EXPIRED
        assert reader.ax.front_pid == NOTES["pid"]
    assert reader.ax.front_pid == MUSIC["pid"]


def test_timer_release_cannot_take_the_front_from_a_new_app() -> None:
    reader, target = pinned_reader()
    clock = FakeClock()
    scheduler = ManualScheduler(clock)
    scope = make_scope(reader, Hands(), clock, scheduler, Safety())
    with scope.using(target) as decision:
        assert decision.is_allowed
    scheduler.advance(0.3)
    reader.by_pid[900] = dict(MUSIC, pid=900)
    reader.ax.front_pid = 900
    with scope.using(target) as after:
        assert not after.is_allowed
    assert reader.ax.front_pid == 900
