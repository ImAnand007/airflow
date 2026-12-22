from __future__ import annotations

import pytest

from runtime.actions import parse_line
from runtime.chain import STALE_CHAIN
from runtime.executor import DONE, FAILED, NOOP, STALE
from runtime.fast import config
from runtime.judging.completion import ACT_FIRST, NOTHING_DONE
from runtime.longtask import AutomaticTurns
from runtime.replanwait import RoundState
from runtime.session_types import Report
from runtime.taskends import (
    IDLE,
    NO_ACTION,
    NO_ACTION_REPLY,
    Ending,
    TaskEnds,
    drop_chain,
    idle_rounds_limit,
)
from tests.support.longtask_fakes import BoardSession, Planner


def new_report() -> Report:
    return Report(lang="en", transcript="do it")


def ending(report: Report, history: list[str] | None = None, round_wait: RoundState | None = None,
           is_cloud: bool = True, had_a_line: bool = True, ran_an_action: bool = True) -> Ending:
    return Ending(report, history if history is not None else [], round_wait or RoundState(),
                  is_cloud, had_a_line, ran_an_action)


def test_a_dropped_line_is_told_to_a_planner_that_can_be_asked_again() -> None:
    history: list[str] = []

    stopped, replan = drop_chain(history, parse_line("paste"), True)

    assert (stopped, replan) == (False, True)
    assert history == [f"paste   -> {STALE}: {STALE_CHAIN}"]


def test_a_dropped_line_stops_a_planner_that_cannot_be_asked_again() -> None:
    history: list[str] = []

    assert drop_chain(history, parse_line("paste"), False) == (True, False)
    assert history == []


def test_a_cloud_reply_that_ends_without_done_is_asked_again() -> None:
    assert TaskEnds().round_ended(ending(new_report()))


@pytest.mark.parametrize(("status", "goes_on"), [(DONE, True), (NOOP, True), (FAILED, False)])
def test_a_reply_that_ends_on_a_line_with_nothing_to_do_on_the_mac_is_asked_again(status: str, goes_on: bool) -> None:
    report = new_report()
    report.actions.append({"line": 'note "the first is amber"', "status": status})

    assert TaskEnds().round_ended(ending(report)) is goes_on


def test_a_local_planner_that_runs_out_of_lines_is_not_asked_again() -> None:
    assert not TaskEnds().round_ended(ending(new_report(), is_cloud=False))


def test_a_request_that_already_ended_is_not_asked_again() -> None:
    stopped = new_report()
    stopped.stopped = True

    assert not TaskEnds().round_ended(ending(stopped))


def test_a_reply_with_no_action_line_is_told_the_format_once_and_then_ends_the_task() -> None:
    silent = new_report()
    ends = TaskEnds()
    end = ending(silent, had_a_line=False, ran_an_action=False)

    assert ends.round_ended(end)
    assert end.history == [NO_ACTION_REPLY]

    assert not ends.round_ended(end)
    assert silent.error == NO_ACTION and not silent.finished


def test_rounds_that_only_ask_to_read_end_the_task_at_the_limit() -> None:
    reading = new_report()
    ends = TaskEnds()
    reading_round = ending(reading, round_wait=RoundState(read_only_replan=True), ran_an_action=False)

    for _ in range(idle_rounds_limit() - 1):
        assert ends.round_ended(reading_round)
    assert not ends.round_ended(reading_round)

    assert reading.error == IDLE.format(n=idle_rounds_limit())


@pytest.mark.parametrize("round_wait", [RoundState(), RoundState(idle_wait=True)])
def test_a_round_that_acted_or_waited_restarts_the_count_of_rounds_with_no_action(round_wait: RoundState) -> None:
    idle = new_report()
    ends = TaskEnds()
    reading_round = ending(idle, round_wait=RoundState(read_only_replan=True), ran_an_action=False)
    for _ in range(idle_rounds_limit() - 1):
        assert ends.round_ended(reading_round)

    assert ends.round_ended(ending(idle, round_wait=round_wait))
    assert not idle.error
    assert ends.round_ended(reading_round) and not idle.error


def test_the_idle_limit_is_read_from_the_data(monkeypatch) -> None:
    monkeypatch.setitem(config(), "idle_rounds", 1)
    idle = new_report()

    assert not TaskEnds().round_ended(ending(idle, round_wait=RoundState(read_only_replan=True),
                                             ran_an_action=False))
    assert idle.error == IDLE.format(n=1)


def test_a_reply_that_ends_without_done_gets_another_round() -> None:
    planner = Planner(["erase", "done"])
    session = BoardSession(planner)

    report = session.handle("erase the marks", "en")

    assert session.ex.ran == ["erase"] and report.finished
    assert len(planner.turns) == 2


def test_a_reply_that_ends_on_a_line_that_could_not_run_is_not_asked_again() -> None:
    planner = Planner(["press #1", "press #1"])
    session = BoardSession(planner)

    report = session.handle("do the thing", "en", forbid=("press",))

    assert len(planner.turns) == 1 and report.actions[-1]["status"] == "skipped"


def test_a_reply_with_no_action_line_is_told_the_format_and_asked_again() -> None:
    planner = Planner(["I could not find a line.", "press #1\ndone"])
    session = BoardSession(planner)

    report = session.handle("press it", "en")

    assert NO_ACTION_REPLY in planner.turns[1]["history"]
    assert report.finished and len(planner.turns) == 2


def test_a_second_reply_with_no_action_line_ends_the_task_with_an_error() -> None:
    planner = Planner(["One moment.", "Still nothing."])
    session = BoardSession(planner)

    report = session.handle("press it", "en")

    assert report.error == NO_ACTION and not report.finished and not report.stopped
    assert len(planner.turns) == 2


def test_rounds_that_only_read_end_the_task() -> None:
    planner = Planner(["read"] * 8)
    session = BoardSession(planner, rounds=8)

    report = session.handle("read it", "en")

    assert len(planner.turns) == idle_rounds_limit()
    assert report.error == IDLE.format(n=idle_rounds_limit())


def test_a_reply_that_only_says_long_ends_the_task_as_idle() -> None:
    planner = Planner(["long"] * 12)
    session = BoardSession(planner, rounds=40)

    report = session.handle("play a game", "en")

    assert report.error == IDLE.format(n=idle_rounds_limit())
    assert len(planner.turns) == idle_rounds_limit() + 1


def test_a_long_task_that_declares_done_before_acting_gets_one_corrective_round() -> None:
    planner = Planner(["done"])
    session = BoardSession(planner, rounds=3)

    report = session.handle("play a game", "en", max_rounds=AutomaticTurns(3))

    assert report.error == NOTHING_DONE and not report.finished
    assert len(planner.turns) == 3
    assert ACT_FIRST in planner.turns[1]["history"]


def test_a_long_task_that_acts_after_the_corrective_round_finishes() -> None:
    planner = Planner(["done", "press #1\ndone"])
    session = BoardSession(planner, rounds=3)

    report = session.handle("play a game", "en", max_rounds=AutomaticTurns(3))

    assert report.finished and session.ex.ran == ["press #1"] and not report.error


def test_a_long_task_may_tell_the_user_there_is_nothing_to_do() -> None:
    planner = Planner(['answer "There is nothing to do."\ndone'])
    session = BoardSession(planner, rounds=3)

    report = session.handle("play a game", "en", max_rounds=AutomaticTurns(3))

    assert report.finished and report.answer and not report.error
