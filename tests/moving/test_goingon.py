from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from runtime.actions import Action
from runtime.longtask import AutomaticTurns, Budget
from runtime.mishaps import NOT_SEEN, Mishaps
from runtime.planner import Call
from runtime.revision import Revision
from runtime.session import Report
from runtime.snapshot import Snapshot
from tests.moving.worlds import LiveSession, Planner

BROKE = "Something in Airflow failed, so I could not finish."
PRESS, SECOND_PRESS = "press #1 100 100", "press #1 200 200"
TASK = AutomaticTurns(16)
PRICE = "It costs 40 euros"
SECONDS_BEFORE_THE_FAULT = 0.5


@pytest.fixture(autouse=True)
def folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AIRFLOW_LOGS", str(tmp_path))


class PaidPlanner(Planner):
    """A planner that costs a dollar for each answer."""

    def plan(self, lang: str, transcript: str, snapshot: Snapshot, history: list[str], notes: list[str] | None = None,
             picture: str | None = None, system: str | None = None) -> Iterator[Action]:
        for action in super().plan(lang, transcript, snapshot, history, notes, picture, system):
            self.last.cost_usd = 1.0
            yield action


class KeptSession(LiveSession):
    """A session that keeps the reports it writes out."""

    def __init__(self, *replies: str) -> None:
        super().__init__(*replies)
        self.brain = PaidPlanner(replies, self.pixels, slow_turns=9)
        self.written: list[Report] = []

    def _write(self, report: Report) -> None:
        self.written.append(report)


def fails_at(session: LiveSession, name: str, *calls: int) -> None:
    """Have one method of a session fail at these calls of it, and only then."""
    call: Callable[..., object] = getattr(session, name)
    made: list[int] = []

    def fails(*given: object, **named: object) -> object:
        made.append(1)
        if len(made) in calls:
            raise AttributeError(name)
        return call(*given, **named)

    setattr(session, name, fails)


def lines_run(session: LiveSession) -> list[str]:
    return [line for line, *_ in session.ex.ran]


def test_a_fault_anywhere_in_a_turn_starts_the_request_again_from_what_was_done() -> None:
    session = KeptSession("look", f"{PRESS}\nlook", f"{SECOND_PRESS}\nlook", "done")
    fails_at(session, "_observe", 3)

    report = session.handle("open the board", "en")

    history = session.brain.turns[2]["history"]
    assert report.finished and lines_run(session) == report.executed == [PRESS, SECOND_PRESS]
    assert any(line.startswith(PRESS) for line in history) and "starts again on this request" in history[-1]


def test_a_task_that_was_done_when_this_mac_failed_ends_well() -> None:
    session = KeptSession("look", PRESS, "done")
    fails_at(session, "_observe", 3)

    report = session.handle("open the board", "en", max_rounds=TASK)

    assert report.finished and not report.error and len(session.brain.turns) == 3


def test_a_line_that_was_dropped_before_the_fault_does_not_refuse_the_end() -> None:
    session = KeptSession(PRESS, "done")
    record = session._record_fault

    def drops_a_line_first(report: Report, *given: object) -> None:
        report.drop_stale(SECOND_PRESS, 0.0, [], ("generation", "it moved"))
        record(report, *given)

    session._record_fault = drops_a_line_first
    fails_at(session, "_observe", 2)

    report = session.handle("open the board", "en", max_rounds=TASK)

    assert report.finished and report.stale_dropped == 1


def test_an_answer_told_before_the_fault_is_what_the_person_hears() -> None:
    session = KeptSession(f'answer "{PRICE}"\n{PRESS}', "done")
    fails_at(session, "_observe", 2)

    report = session.handle("tell me what the ticket costs and open the board", "en", max_rounds=TASK)

    assert report.finished and report.answer == PRICE


@pytest.mark.parametrize("step", ["_keep_step", "log"])
def test_a_line_that_ran_is_told_when_the_fault_came_right_after_it(step: str) -> None:
    session = KeptSession(PRESS, "done")
    fails_at(session, step, 1)

    report = session.handle("open the board", "en", max_rounds=TASK)

    assert session.brain.turns[1]["history"][0] == f"{PRESS}   -> done: {NOT_SEEN}"
    assert report.finished and lines_run(session) == report.executed == [PRESS]


def test_a_task_that_had_ended_is_not_started_again() -> None:
    session = KeptSession(PRESS, "done", SECOND_PRESS)
    fails_at(session, "_account", 2)

    report = session.handle("open the board", "en")

    assert report.finished and not report.error and len(session.brain.turns) == 2


def test_the_call_of_the_request_before_is_not_paid_again() -> None:
    session = KeptSession()
    session.brain.last = Call(provider="fake", model="fake", cost_usd=1.0)
    fails_at(session, "_observe", 1, 2)

    report = session.handle("open the board", "en")

    assert (report.cost_usd, report.cloud_calls, len(session.brain.turns)) == (0.0, 0, 0)


def test_both_parts_are_one_report_that_counts_each_call_once() -> None:
    session = KeptSession("look", PRESS, "done")
    fails_at(session, "_observe", 2, 3)

    report = session.handle("open the board", "en")

    assert session.written == [report] and report.error == BROKE
    assert report.cost_usd == report.cloud_calls == len(report.brain_calls) == len(session.brain.turns) == 1


class LimitedSession(KeptSession):
    """A session whose requests may cost two dollars and take some seconds."""

    seconds = 1000.0

    def _with_its_time(self, budget: Budget) -> Budget:
        budget.most_usd, budget.longest_s = 2.0, self.seconds

        return super()._with_its_time(budget)


def test_what_was_spent_before_a_fault_counts_against_the_limit_of_the_request() -> None:
    session = LimitedSession("look", f"{PRESS}\nlook", SECOND_PRESS)
    fails_at(session, "_observe", 3)

    report = session.handle("open the board", "en")

    assert "cost limit" in report.error and len(session.brain.turns) == 2


@pytest.mark.parametrize(("seconds_won", "turns"), [(0.0, 0), (100.0, 1)])
def test_the_time_before_a_fault_counts_against_the_limit_as_the_progress_of_the_task_moved_it(
        seconds_won: float, turns: int) -> None:
    session = LimitedSession("done")
    session.seconds = SECONDS_BEFORE_THE_FAULT
    record = session._record_fault

    def slowly(report: Report, error: Exception, mishaps: Mishaps, budget: Budget) -> None:
        time.sleep(SECONDS_BEFORE_THE_FAULT)
        budget.longest_s += seconds_won
        record(report, error, mishaps, budget)

    session._record_fault = slowly
    fails_at(session, "_observe", 1)

    report = session.handle("open the board", "en")

    assert len(session.brain.turns) == turns and ("time limit" in report.error) == (not turns)


def test_a_request_whose_words_changed_meanwhile_does_not_start_again() -> None:
    session = KeptSession("look", PRESS, "done")
    session.revision = Revision(session.ex.stop)
    observe, calls = session._observe, []

    def fails_once(*given: object) -> bool:
        calls.append(given)
        if len(calls) > 1:
            return observe(*given)
        session.revision.change()
        raise AttributeError

    session._observe = fails_once
    session.handle("open the board", "en")

    assert session.brain.turns == [] and session.ex.ran == [] and len(session.written) == 1


def test_a_request_starts_again_only_once() -> None:
    session = KeptSession(*[PRESS] * 9)
    fails_at(session, "_observe", 1, 2, 3)

    report = session.handle("open the board", "en")

    assert report.error == BROKE and session.brain.turns == []


def test_what_was_written_down_and_read_before_a_fault_is_told_after_it() -> None:
    session = KeptSession("read", f'remember "store A asks for 40 euros"\n{PRESS}', "done")
    session._read = lambda is_cloud: ("Page text", ["Store A", "Delivery on Monday"])
    fails_at(session, "_observe", 3)

    report = session.handle("open both stores and buy at the cheaper one", "en", max_rounds=TASK)

    notes = "\n".join(session.brain.turns[2]["notes"])
    assert "store A asks for 40 euros" in notes and "Delivery on Monday" in notes
    assert report.finished


def test_a_request_knows_nothing_of_what_the_one_before_wrote_down() -> None:
    session = KeptSession(f'remember "store A asks for 40 euros"\n{PRESS}', "done", "done")
    fails_at(session, "_observe", 2)

    session.handle("open both stores", "en", max_rounds=TASK)
    session.handle("open the board", "en", max_rounds=TASK)

    assert "40 euros" not in "\n".join(session.brain.turns[2]["notes"])


def test_a_task_that_waits_for_somebody_else_is_still_allowed_to_after_a_fault() -> None:
    session = KeptSession(f"long\n{PRESS}", "done")
    before, budgets = session._budget, []
    session._budget = lambda rounds: budgets.append(before(rounds)) or budgets[-1]
    fails_at(session, "_observe", 2)

    session.handle("play a game against the other side", "en", max_rounds=TASK)

    assert [budget.long for budget in budgets] == [True, True]
    assert budgets[1].rounds >= budgets[0].rounds and budgets[1].limits == budgets[0].limits


def test_what_ran_right_before_a_fault_is_given_time_to_show() -> None:
    session = KeptSession(PRESS, "done")
    session.settle_s, waited = 0.3, []
    session.reader.pump = lambda seconds: waited.append((seconds, len(session.brain.turns)))
    fails_at(session, "_keep_step", 1)

    session.handle("open the board", "en", max_rounds=TASK)

    assert (0.3, 1) in waited
