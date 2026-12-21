import json
import os
from pathlib import Path

import pytest

from tests.system.test_debugfollow_helpers import (
    Clock,
    fake_project,
    rows_from_stdout,
    run_cli,
)
from tools.debug.records import RawRow


def test_bounded_follow_ignores_wall_clock_forward_jump(tmp_path: Path) -> None:
    clock = Clock()

    def jump_forward() -> None:
        clock.now += 1000.0

    clock.on_sleep = jump_forward
    code, stdout, stderr, _ = run_cli(["--logs", str(tmp_path), "--follow", "--seconds", "1.0"], clock=clock)

    assert code == 0 and stdout == "" and "stopped" in stderr
    assert clock.elapsed == pytest.approx(1.0)


def test_bounded_follow_ignores_wall_clock_backward_jump(tmp_path: Path) -> None:
    clock = Clock()

    def jump_backward() -> None:
        if clock.now > 900.0:
            clock.now -= 2000.0

    clock.on_sleep = jump_backward
    code, _, stderr, _ = run_cli(["--logs", str(tmp_path), "--follow", "--seconds", "0.5"], clock=clock)

    assert code == 0 and "stopped" in stderr
    assert clock.elapsed == pytest.approx(0.5)


def test_follow_checks_deadline_while_emitting_backlog(tmp_path: Path) -> None:
    clock = Clock()

    def advancing_project(source: str, raw: RawRow) -> RawRow:
        clock.now += 1.0
        clock.elapsed += 1.0
        return fake_project(source, raw)

    def add_backlog() -> None:
        path = tmp_path / "session.jsonl"
        if not path.exists():
            lines = [json.dumps({"t": index, "v": f"v{index}"}) + "\n" for index in range(20)]
            path.write_text("".join(lines), encoding="utf-8")

    clock.on_sleep = add_backlog
    code, stdout, stderr, _ = run_cli(
        ["--logs", str(tmp_path), "--follow", "--seconds", "1.5"],
        projector=advancing_project,
        clock=clock,
    )

    assert code == 0 and "stopped" in stderr
    assert len(rows_from_stdout(stdout)) == 1


def test_live_refreshes_heartbeat_while_emitting_backlog(tmp_path: Path) -> None:
    clock = Clock()
    marker = tmp_path / "debug.active"
    observed: list[float] = []

    def advancing_project(source: str, raw: RawRow) -> RawRow:
        if marker.exists():
            observed.append(os.lstat(marker).st_mtime)
        clock.now += 2.0
        clock.elapsed += 2.0
        return fake_project(source, raw)

    def add_backlog() -> None:
        path = tmp_path / "session.jsonl"
        if not path.exists():
            lines = [json.dumps({"t": index, "v": f"v{index}"}) + "\n" for index in range(20)]
            path.write_text("".join(lines), encoding="utf-8")

    clock.on_sleep = add_backlog
    code, _, stderr, _ = run_cli(
        ["--logs", str(tmp_path), "--live", "--seconds", "20"],
        projector=advancing_project,
        clock=clock,
    )

    assert code == 0 and "stopped" in stderr
    assert observed and max(observed) > observed[0]
