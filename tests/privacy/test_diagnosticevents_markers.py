from __future__ import annotations

import os
from pathlib import Path

import pytest

from runtime import diagnosticmarker, diagnostics
from runtime.executor import STALE
from runtime.session_types import Report
from tests.privacy.test_diagnosticevents_support import (
    NOW,
    ROW_KEYS,
    RUN_PATTERN,
    FakeClock,
    build_session,
    read_events,
    write_marker,
)


def symlink_or_skip(link: Path, target: Path, *, is_directory: bool = False) -> None:
    try:
        link.symlink_to(target, target_is_directory=is_directory)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks are unavailable")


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
        target.write_text("", encoding="utf-8")
        target.chmod(0o600)
        os.utime(target, (clock.now, clock.now))
        if case == "symlink":
            symlink_or_skip(folder / diagnosticmarker.MARKER_NAME, target)
        else:
            try:
                os.link(target, folder / diagnosticmarker.MARKER_NAME)
            except (OSError, NotImplementedError):
                pytest.skip("hardlinks are unavailable")
    elif case == "directory":
        (folder / diagnosticmarker.MARKER_NAME).mkdir()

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


def test_plan_without_planning_advances_turn_without_emitting(tmp_path: Path) -> None:
    clock = FakeClock()
    write_marker(tmp_path, clock.now)
    trace = diagnostics.trace_for(str(tmp_path / "session.jsonl"), clock=clock)

    trace.plan(1, planning=False)
    trace.dispatch("press")
    trace.plan(2, planning=True)
    trace.end("done")

    rows = read_events(tmp_path / diagnostics.LOG_NAME)
    assert [row["event"] for row in rows] == ["start", "dispatch", "plan", "end"]
    assert rows[1]["turn"] == 1 and rows[1]["step"] == 1
    assert rows[2]["turn"] == 2 and rows[2]["step"] == 0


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
    assert len({row["run"] for row in rows}) == 1 and RUN_PATTERN.fullmatch(str(rows[0]["run"]))
    assert "verb" not in rows[2] and rows[3]["verb"] == "press"
    assert "status" not in rows[3] and "reason" not in rows[3]
    assert rows[4]["status"] == STALE and rows[4]["reason"] == "region"
    assert "reason" not in rows[5]
    assert "hunter2" not in raw and "private selection" not in raw and "not_a_code" not in raw


@pytest.mark.parametrize(("reason", "line", "expected"), [
    ("chain", 'press #1 "secret user text"', ("press", "chain")),
    ("chain_target", 'open_app "Notes"', ("open_app", "chain_target")),
    ("generation", "press #1", None),
    ("chain", "not_a_verb #1", None),
    ("chain", "", None),
])
def test_chain_rejection_records_only_known_verbs(
    reason: str, line: str, expected: tuple[str, str] | None, tmp_path: Path
) -> None:
    clock = FakeClock()
    write_marker(tmp_path, clock.now)
    trace = diagnostics.trace_for(str(tmp_path / "session.jsonl"), clock=clock)
    report = Report(lang="en", transcript="")
    report.not_run(line, (STALE, "stale"), 1.0, reason)

    diagnostics.record_chain_rejection(trace, report)

    path = tmp_path / diagnostics.LOG_NAME
    rows = read_events(path)
    if expected is None:
        assert [row["event"] for row in rows] == ["start"]
    else:
        assert rows[-1]["event"] == "result"
        assert (rows[-1]["verb"], rows[-1]["reason"]) == expected
    assert "secret user text" not in path.read_text(encoding="utf-8")
