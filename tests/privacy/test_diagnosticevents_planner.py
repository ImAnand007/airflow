from __future__ import annotations

from pathlib import Path

from runtime import diagnostics
from runtime.actions import Action
from runtime.executor import DONE, STALE
from tests.privacy.test_diagnosticevents_support import (
    FakeClock,
    RecordingExecutor,
    build_session,
    read_events,
    write_marker,
)


def test_each_planner_turn_is_recorded(tmp_path: Path) -> None:
    clock = FakeClock()
    write_marker(tmp_path, clock.now)
    session = build_session(tmp_path, ['open_app "Notes"', "done"], clock)

    report = session.handle("open notes", "en")

    rows = read_events(tmp_path / diagnostics.LOG_NAME)
    assert report.finished
    assert [row["event"] for row in rows] == ["start", "plan", "dispatch", "result", "plan", "end"]
    assert [row["turn"] for row in rows if row["event"] == "plan"] == [1, 2]
    assert rows[3]["status"] == rows[-1]["status"] == DONE


def test_precomputed_plan_does_not_emit_a_planner_turn(tmp_path: Path) -> None:
    clock = FakeClock()
    write_marker(tmp_path, clock.now)
    session = build_session(tmp_path, ["done"], clock)
    first_plan = [Action("open_app", text="Notes")]

    report = session.handle("open notes", "en", first_snap=session._read_front(), first_plan=first_plan)

    rows = read_events(tmp_path / diagnostics.LOG_NAME)
    assert report.finished
    assert [row["turn"] for row in rows if row["event"] == "plan"] == [2]
    dispatch = next(row for row in rows if row["event"] == "dispatch")
    assert dispatch["turn"] == 1 and dispatch["step"] == 1


def test_chain_follow_stale_rejection_is_recorded(tmp_path: Path) -> None:
    clock = FakeClock()
    write_marker(tmp_path, clock.now)
    executor = RecordingExecutor()
    executor.dry_run = False
    session = build_session(tmp_path, ["press #1\npress #2", "done"], clock, executor)

    report = session.handle("press the buttons", "en")

    rows = read_events(tmp_path / diagnostics.LOG_NAME)
    rejections = [row for row in rows if row["event"] == "result" and row["status"] == STALE]
    assert report.finished
    assert len(rejections) == 1
    assert rejections[0]["verb"] == "press"
    assert rejections[0]["reason"] == "chain_target"
    assert rejections[0]["step"] == 2
