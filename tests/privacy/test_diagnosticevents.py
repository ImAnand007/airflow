from __future__ import annotations

import json
import os
import re
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace

import pytest

from runtime import diagnostics
from runtime.actions import Action, parse
from runtime.axtree import Element, Snapshot
from runtime.executor import DONE, STALE, Result
from runtime.planner import Call
from runtime.safety import StopFlag
from runtime.session import Session
from runtime.session_types import Report

NOW = 1_700_000_000.0
RUN_PATTERN = re.compile(r"^[0-9a-f]{16}$")
ROW_KEYS = {"time", "event", "run", "turn", "step", "elapsed_ms", "verb", "status", "reason"}


class FakeClock:
    def __init__(self, now: float = NOW) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


def write_marker(folder: Path, now: float = NOW, mode: int = 0o600, contents: str = "") -> None:
    marker = folder / diagnostics.MARKER_NAME
    marker.write_text(contents, encoding="utf-8")
    marker.chmod(mode)
    os.utime(marker, (now, now))


def symlink_or_skip(link: Path, target: Path, *, is_directory: bool = False) -> None:
    try:
        link.symlink_to(target, target_is_directory=is_directory)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks are unavailable")


def read_events(path: Path) -> list[dict[str, object]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


class FakePlanner:
    cloud = False

    def __init__(self, replies: list[str]) -> None:
        self.replies = list(replies)
        self.last = Call()

    def plan(self, lang: str, transcript: str, snap: Snapshot, history: list[str]) -> Iterator[Action]:
        self.last = Call(provider="fake", model="fake")
        yield from parse(self.replies.pop(0) if self.replies else "done")


class RecordingExecutor:
    dry_run = True

    def __init__(self, debug_path: Path | None = None, clock: FakeClock | None = None,
                 advance_seconds: float = 0.0) -> None:
        self.stop = StopFlag()
        self.debug_path = debug_path
        self.clock = clock
        self.advance_seconds = advance_seconds
        self.events_at_run: list[str] = []

    def run(self, action: Action, snap: Snapshot | None, lang: str, wait: bool = True) -> Result:
        if self.debug_path is not None and self.debug_path.exists():
            self.events_at_run = [str(row["event"]) for row in read_events(self.debug_path)]
        if self.clock is not None:
            self.clock.now += self.advance_seconds

        return Result(DONE, action.line())


class RejectingVisual:
    def __init__(self, reason: str) -> None:
        self.reason = reason

    def arm(self, snapshot: Snapshot, watches: object = None) -> None:
        pass

    def confirmed(self, action: Action, snapshot: Snapshot, origin: object, read: object) -> Snapshot | None:
        return None

    def close(self) -> None:
        pass


class TracedSession(Session):
    def __init__(self, brain: FakePlanner, executor: RecordingExecutor, log_path: Path, clock: FakeClock) -> None:
        reader = SimpleNamespace(pump=lambda *_: None)
        super().__init__(brain, executor, reader, log=lambda *_: None, watch_factory=lambda: None)
        self._trace_path = str(log_path)
        self._clock = clock

    def debug_trace(self, log_path: str) -> diagnostics.DebugTrace:
        return diagnostics.trace_for(self._trace_path, clock=self._clock)

    def _read_front(self, heard: object = None) -> Snapshot:
        return Snapshot(app={"name": "X", "bundle_id": "x", "pid": 1},
                        elements=[Element(1, "AXButton", "button", "Ok", handle="h")])

    def _write(self, report: Report) -> None:
        pass


def build_session(folder: Path, replies: list[str], clock: FakeClock,
                  executor: RecordingExecutor | None = None) -> TracedSession:
    return TracedSession(FakePlanner(replies), executor or RecordingExecutor(),
                         folder / "session.jsonl", clock)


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
    result = next(row for row in read_events(path) if row["event"] == "result")
    assert report.stale_dropped == 1
    assert result["status"] == STALE and result["verb"] == "press"
    if expected is None:
        assert "reason" not in result and reason not in path.read_text(encoding="utf-8")
    else:
        assert result["reason"] == expected


@pytest.mark.parametrize("case", ["missing", "old", "future", "wide", "hardlink", "symlink", "directory", "nonempty",
                                  "writable_directory", "foreign_owned"])
def test_untrusted_or_stale_markers_do_not_enable_debug(case: str, tmp_path: Path) -> None:
    clock = FakeClock()
    folder = tmp_path / case
    folder.mkdir()
    if case == "old":
        write_marker(folder, clock.now - 10.5)
    elif case == "future":
        write_marker(folder, clock.now + 1.0)
    elif case == "wide":
        if os.name != "posix":
            pytest.skip("POSIX permissions")
        write_marker(folder, clock.now, mode=0o644)
    elif case == "nonempty":
        write_marker(folder, clock.now, contents="private marker contents\n")
    elif case == "writable_directory":
        if os.name != "posix":
            pytest.skip("POSIX permissions")
        write_marker(folder, clock.now)
        folder.chmod(0o770)
    elif case == "foreign_owned":
        if os.name != "posix" or os.geteuid() != 0:
            pytest.skip("changing directory ownership requires root")
        write_marker(folder, clock.now)
        os.chown(folder, os.getuid() + 1, -1)
    elif case in ("hardlink", "symlink"):
        target = folder / "target.txt"
        target.write_text("marker contents are never copied\n", encoding="utf-8")
        if case == "symlink":
            symlink_or_skip(folder / diagnostics.MARKER_NAME, target)
        else:
            try:
                os.link(target, folder / diagnostics.MARKER_NAME)
            except (OSError, NotImplementedError):
                pytest.skip("hardlinks are unavailable")
    elif case == "directory":
        (folder / diagnostics.MARKER_NAME).mkdir()

    session = build_session(folder, ['open_app "Notes"\ndone'], clock)
    session.handle("open notes", "en")

    assert not (folder / diagnostics.LOG_NAME).exists()


def test_a_symlinked_log_directory_is_not_trusted(tmp_path: Path) -> None:
    clock = FakeClock()
    write_marker(tmp_path, clock.now)
    link = tmp_path / "link"
    symlink_or_skip(link, tmp_path, is_directory=True)
    session = build_session(link, ['open_app "Notes"\ndone'], clock)

    session.handle("open notes", "en")

    assert not (tmp_path / diagnostics.LOG_NAME).exists()


def test_elapsed_time_uses_monotonic_clock_instead_of_wall_clock(tmp_path: Path) -> None:
    wall, monotonic = FakeClock(), FakeClock(100.0)
    write_marker(tmp_path, wall.now)
    trace = diagnostics.trace_for(str(tmp_path / "session.jsonl"), clock=wall, monotonic=monotonic)

    wall.now += 4.0
    monotonic.now += 0.25
    trace.plan(1)

    rows = read_events(tmp_path / diagnostics.LOG_NAME)
    assert [row["time"] for row in rows] == [round(NOW, 3), round(NOW + 4.0, 3)]
    assert [row["elapsed_ms"] for row in rows] == [0.0, 250.0]


def test_raw_strings_never_enter_debug_rows(tmp_path: Path) -> None:
    clock = FakeClock()
    write_marker(tmp_path, clock.now)
    trace = diagnostics.trace_for(str(tmp_path / "session.jsonl"), clock=clock)

    trace.plan(1)
    trace.dispatch("open_app hunter2")
    trace.result("press", "not_a_code", "private selection")
    trace.rejected("press", STALE, "region")
    trace.rejected("press", STALE, "raw hunter2")

    path = tmp_path / diagnostics.LOG_NAME
    raw = path.read_text(encoding="utf-8")
    rows = read_events(path)
    assert [row["event"] for row in rows] == ["start", "plan", "dispatch", "result", "result", "result"]
    assert all(set(row) <= ROW_KEYS for row in rows)
    assert "verb" not in rows[2] and rows[3]["verb"] == "press"
    assert "status" not in rows[3] and "reason" not in rows[3]
    assert rows[4]["status"] == STALE and rows[4]["reason"] == "region"
    assert "reason" not in rows[5]
    assert "hunter2" not in raw and "private selection" not in raw and "not_a_code" not in raw
