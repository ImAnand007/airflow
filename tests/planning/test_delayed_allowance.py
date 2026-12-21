import pytest

from runtime.binding import Binding
from runtime.longtask import AutomaticTurns, COST_LIMIT, WAIT_CEILING_SECONDS
from runtime.progress.tracker import UNVERIFIED
from runtime.snapshot import Snapshot
from tests.support.longtask_fakes import BoardSession, Planner, Quiet


class DelayedSession(BoardSession):
    frozen = False
    private = False

    def _read_front(self, heard: object) -> Snapshot:
        snapshot = super()._read_front(heard)
        count = len(self.ex.ran)
        if count == 2 and (self.frozen or 0.25 not in self.reader.pumped):
            count -= 1

        snapshot.binding = Binding(count // 4)
        snapshot.texts = [f"Record {count % 4}"]
        return snapshot

    def _is_private_page(self, url: str | None, bundle_id: str | None) -> bool:
        return self.private and 0.25 in self.reader.pumped


@pytest.mark.parametrize("explicit_wait", [True, False])
def test_late_confirmation_can_continue_across_windows(explicit_wait: bool) -> None:
    replies = ["press #1"] * 2 + ["wait"] * explicit_wait + ["press #1"] * 18 + ["done"]
    session = DelayedSession(Planner(replies))

    report = session.handle("Control", "en", max_rounds=AutomaticTurns(2 + explicit_wait))

    assert report.finished and not report.error
    assert len(session.ex.ran) == 20
    assert len(session.brain.turns) == len(replies)
    assert session.reader.pumped.count(0.25) == 1
    assert report.no_effect_steps == 0


@pytest.mark.parametrize("explicit_wait", [True, False])
def test_a_frozen_result_gets_one_observation_and_no_extra_planner_call(explicit_wait: bool) -> None:
    session = DelayedSession(Planner(["press #1"] * 2 + ["wait"] * explicit_wait + ["press #2"]))
    session.frozen = True

    report = session.handle("Control", "en", max_rounds=AutomaticTurns(2 + explicit_wait))

    assert not report.finished and report.error == UNVERIFIED
    assert len(session.ex.ran) == 2
    assert len(session.brain.turns) == 2 + explicit_wait
    assert sum(session.reader.pumped) == (WAIT_CEILING_SECONDS if explicit_wait else 0.25)


def test_private_window_after_a_delay_cannot_earn_a_new_turn() -> None:
    session = DelayedSession(Planner(["press #1", "press #1", "press #2"]))
    session.private = True

    report = session.handle("Control", "en", max_rounds=AutomaticTurns(2))

    assert not report.finished and report.error == UNVERIFIED
    assert len(session.brain.turns) == 2
    assert session.reader.pumped.count(0.25) == 1


def test_cancel_during_a_delayed_observation_prevents_the_next_action() -> None:
    session = DelayedSession(Planner(["press #1", "press #1", "press #2"]))

    class Interrupt(Quiet):
        def pump(self, seconds: float) -> None:
            super().pump(seconds)
            if seconds == 0.25:
                session.ex.stop.set()

    session.reader = Interrupt()
    report = session.handle("Control", "en", max_rounds=AutomaticTurns(2))

    assert report.stopped and not report.finished
    assert len(session.brain.turns) == 2
    assert len(session.ex.ran) == 2


def test_a_fixed_turn_limit_never_triggers_a_delay() -> None:
    session = DelayedSession(Planner(["press #1", "press #1", "press #2"]))

    report = session.handle("Control", "en", max_rounds=2)

    assert not report.finished and report.error == UNVERIFIED
    assert len(session.brain.turns) == 2
    assert 0.25 not in session.reader.pumped


def test_one_wait_does_not_consume_the_decision_earned_by_a_verified_change() -> None:
    session = DelayedSession(Planner(["press #1", "wait", "press #2", "done"]))

    report = session.handle("Control", "en", max_rounds=AutomaticTurns(1))

    assert report.finished and not report.error
    assert session.ex.ran == ["press #1", "press #2"]
    assert sum(session.reader.pumped) == WAIT_CEILING_SECONDS


def test_a_second_wait_earns_no_more_decisions() -> None:
    session = DelayedSession(Planner(["press #1", "wait", "wait", "press #2"]))

    report = session.handle("Control", "en", max_rounds=AutomaticTurns(1))

    assert not report.finished and report.error == UNVERIFIED
    assert session.ex.ran == ["press #1"]
    assert len(session.brain.turns) == 3


def test_wait_without_a_preceding_effect_cannot_extend_the_allowance() -> None:
    session = DelayedSession(Planner(["wait", "press #1"]))

    report = session.handle("Control", "en", max_rounds=AutomaticTurns(1))

    assert not report.finished and report.error == UNVERIFIED
    assert not session.ex.ran
    assert len(session.brain.turns) == 1


def test_wait_after_the_last_allowed_change_cannot_raise_the_absolute_limit() -> None:
    session = BoardSession(Planner(["press #1"] * 39 + ["wait", "press #2"]))

    report = session.handle("Control", "en", max_rounds=AutomaticTurns(1))

    assert not report.finished and report.error == UNVERIFIED
    assert len(session.brain.turns) == 40
    assert len(session.ex.ran) == 39


def test_a_late_change_cannot_override_the_cost_limit() -> None:
    session = DelayedSession(Planner(["press #1", "press #1", "wait", "press #2"], cost=0.2))

    report = session.handle("Control", "en", max_rounds=AutomaticTurns(2))

    assert not report.finished and report.error == COST_LIMIT.format(dollars=0.5)
    assert session.ex.ran == ["press #1", "press #1"]
    assert len(session.brain.turns) == 3
