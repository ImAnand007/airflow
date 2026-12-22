from __future__ import annotations

import pytest

from runtime.binding import Binding
from tests.moving.worlds import LiveSession, crawling, quiet


def test_the_lines_of_a_reply_go_out_at_once_where_the_window_moves_by_itself() -> None:
    session = LiveSession("key down\nkey left\nwait 0.3\nkey up\nlook", "done")

    session.handle("steer it to the exit", "en")

    lines = [line for line, _, _ in session.ex.ran]
    first, second, third = (at for _, _, at in session.ex.ran)
    assert lines == ["key down", "key left", "key up"] and session.sent_at_once() == [True, True, True]
    assert session.window_reads == 0
    assert second - first < 0.25
    assert third - second == pytest.approx(0.3, abs=0.08)


def test_the_lines_of_a_quiet_window_run_with_every_check() -> None:
    session = LiveSession("key down\nkey left\nlook", "done", draw=quiet)

    session.handle("move it to the left", "en")

    assert session.sent_at_once() == [False, False]
    assert session.window_reads > 0


def test_a_series_ends_when_another_window_comes_to_the_front() -> None:
    session = LiveSession("key down\nwait 0.3\nkey left\nlook", "done")
    pump = session.reader.pump

    def pump_and_open(seconds: float) -> None:
        pump(seconds)
        session.reader.binding = Binding("other", (0,), "page", "https://other.example.org/")

    session.reader.pump = pump_and_open
    report = session.handle("steer it to the exit", "en")

    assert [line for line, _, _ in session.ex.ran] == ["key down"]
    assert report.actions[1]["status"] == "stale"


def test_a_window_that_stopped_moving_is_worked_with_every_check_again() -> None:
    drawn = [crawling]
    session = LiveSession("key down\nlook", "key up\nlook", "done", draw=lambda at: drawn[0](at), slow_turns=2)
    run = session.ex.run

    def run_and_rest(*given, **named):
        drawn[0] = quiet
        return run(*given, **named)

    session.ex.run = run_and_rest
    session.handle("steer it to the exit", "en")

    assert session.sent_at_once() == [True, False]
