from __future__ import annotations

from runtime.actions import parse_line
from runtime.longtask import AutomaticTurns
from runtime.progress.tracker import Progress
from runtime.session_types import Report
from tests.moving.worlds import LiveSession, page, quiet


def test_a_timed_line_is_never_said_to_have_changed_nothing() -> None:
    session = LiveSession("key down\nlook", "key down\nlook", "key down\nlook", "key down\nlook", "done")

    report = session.handle("steer it to the exit", "en")

    assert len(session.brain.turns) == 5 and not report.repeated
    assert session.brain.turns[-1]["history"].count("key down") == 4


def test_the_same_line_with_no_effect_in_a_quiet_window_still_ends_the_task() -> None:
    session = LiveSession(*["key down\nlook"] * 6, "done", draw=quiet)

    report = session.handle("move it down", "en", max_rounds=AutomaticTurns(8))

    assert report.repeated == "key down"


def test_a_done_right_after_a_timed_line_is_looked_at_once_more() -> None:
    progress = Progress(Report("en", "steer it to the exit"), [], None)
    progress.observe(page())

    progress.sent(parse_line("key down"))

    assert progress.awaiting_effect and progress.request_finish()
