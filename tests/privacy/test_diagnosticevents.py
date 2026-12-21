from __future__ import annotations

import time
from pathlib import Path

import pytest

from runtime import diagnostics
from runtime.executor import DONE, STALE
from tests.privacy.test_diagnosticevents_support import (
    NOW,
    ROW_KEYS,
    RUN_PATTERN,
    FakeClock,
    CheckingVisual,
    RecordingExecutor,
    RejectingVisual,
    build_session,
    read_events,
    write_marker,
)


class SlowFourthClock(FakeClock):
    def __init__(self, slow_call: int = 4) -> None:
        super().__init__()
        self.calls = 0
        self.slow_call = slow_call
        self.slow_call_time = 0.0

    def __call__(self) -> float:
        self.calls += 1
        if self.calls == self.slow_call:
            time.sleep(0.05)
            self.slow_call_time = time.perf_counter()
        return self.now


def test_an_opt_in_command_writes_bounded_jsonl_events(tmp_path: Path) -> None:
    clock = FakeClock()
    write_marker(tmp_path, clock.now)
    session = build_session(tmp_path, ['open_app "Notes"\ndone'], clock)

    report = session.handle("open the private note hunter2", "en")

    path = tmp_path / diagnostics.LOG_NAME
    raw = path.read_text(encoding="utf-8")
    rows = read_events(path)
    assert report.finished
    assert [row["event"] for row in rows] == ["start", "plan", "dispatch", "result", "end"]
    assert all(set(row) <= ROW_KEYS for row in rows)
    assert len({row["run"] for row in rows}) == 1 and RUN_PATTERN.fullmatch(str(rows[0]["run"]))
    assert [row["step"] for row in rows] == [0, 0, 1, 1, 1]
    assert rows[2]["verb"] == "open_app" and rows[3]["status"] == rows[-1]["status"] == DONE
    assert all(isinstance(row[field], (int, float)) for row in rows for field in ("time", "elapsed_ms"))
    assert "hunter2" not in raw and "private note" not in raw and "Notes" not in raw


def test_dispatch_is_recorded_before_the_executor_runs(tmp_path: Path) -> None:
    clock = FakeClock()
    write_marker(tmp_path, clock.now)
    executor = RecordingExecutor(tmp_path / diagnostics.LOG_NAME, clock)
    session = build_session(tmp_path, ['open_app "Notes"\ndone'], clock, executor)

    session.handle("open notes", "en")

    assert executor.events_at_run == ["start", "plan", "dispatch"]
    rows = read_events(tmp_path / diagnostics.LOG_NAME)
    assert [row["event"] for row in rows] == ["start", "plan", "dispatch", "result", "end"]


def test_dispatch_is_recorded_before_the_visual_check(tmp_path: Path) -> None:
    clock = FakeClock()
    write_marker(tmp_path, clock.now)
    visual = CheckingVisual(tmp_path / diagnostics.LOG_NAME)
    session = build_session(tmp_path, ['press #1\ndone'], clock)

    report = session.handle("press the private button", "en", first_observation=visual)

    assert report.finished
    assert visual.events_at_confirmed == ["start", "plan", "dispatch"]


def test_marker_expiry_mid_command_stops_further_events(tmp_path: Path) -> None:
    clock = FakeClock()
    write_marker(tmp_path, clock.now)
    executor = RecordingExecutor(tmp_path / diagnostics.LOG_NAME, clock, advance_seconds=11.0)
    session = build_session(tmp_path, ['open_app "Notes"\ndone'], clock, executor)

    session.handle("open notes", "en")

    assert [row["event"] for row in read_events(tmp_path / diagnostics.LOG_NAME)] == ["start", "plan", "dispatch"]


@pytest.mark.parametrize(("reason", "expected"), [
    ("region", "region"),
    ("structure_window_content", "structure_window_content"),
    ("structure_focus_window_geometry_content_dialog", "structure_focus_window_geometry_content_dialog"),
    ("structure_content_window", None),
    ("structure_focus_focus", None),
    ("hunter2 raw user words", None),
])
def test_visual_stale_rejection_records_only_allowlisted_reasons(
    reason: str, expected: str | None, tmp_path: Path
) -> None:
    clock = FakeClock()
    write_marker(tmp_path, clock.now)
    session = build_session(tmp_path, ['press #1\ndone'], clock)

    report = session.handle("press the private button", "en", first_observation=RejectingVisual(reason))

    path = tmp_path / diagnostics.LOG_NAME
    rows = read_events(path)
    result = next(row for row in rows if row["event"] == "result")
    dispatch = next(row for row in rows if row["event"] == "dispatch")
    assert report.stale_dropped == 1
    assert [row["event"] for row in rows[:4]] == ["start", "plan", "dispatch", "result"]
    assert dispatch["step"] == result["step"] == 1
    assert result["status"] == STALE and result["verb"] == "press"
    if expected is None:
        assert "reason" not in result and reason not in path.read_text(encoding="utf-8")
    else:
        assert result["reason"] == expected


def test_action_result_is_recorded_after_the_timestamp_is_measured(tmp_path: Path) -> None:
    clock = SlowFourthClock()
    write_marker(tmp_path, NOW)
    session = build_session(tmp_path, ['open_app "Notes"\ndone'], clock)
    started_at = time.perf_counter()

    report = session.handle("open notes", "en", t0=started_at)

    action_time = started_at + report.actions[0]["t"] / 1000
    assert report.finished
    assert action_time < clock.slow_call_time - 0.02
