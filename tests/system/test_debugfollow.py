import json
import os
from pathlib import Path

import pytest

from tests.system.test_debugfollow_helpers import (
    Clock,
    fake_project,
    poll_values,
    rows_from_stdout,
    run_cli,
    write_rows,
)
from tools.debug.reader import MAXIMUM_RECORD_BYTES, LogFollower, read_recent
from tools.debug.records import RawRow


def test_snapshot_merges_last_rows_chronologically_and_ignores_other_files(tmp_path: Path) -> None:
    write_rows(tmp_path / "session.jsonl", [{"t": 30, "v": "s1"}, {"t": 10, "v": "s2"}])
    write_rows(tmp_path / "usage.jsonl", [{"t": 20, "v": "u1"}])
    write_rows(tmp_path / "decisions.jsonl", [{"t": 40, "v": "d1"}])
    write_rows(tmp_path / "other.jsonl", [{"t": 99, "v": "ignored"}])
    write_rows(tmp_path / "session.jsonl.1", [{"t": 98, "v": "ignored"}])

    code, stdout, stderr, _ = run_cli(["--logs", str(tmp_path), "--last", "3"])

    assert code == 0 and stderr == ""
    assert [(row["time"], row["value"]) for row in rows_from_stdout(stdout)] == [
        (20, "u1"),
        (30, "s1"),
        (40, "d1"),
    ]
    assert "ignored" not in stdout and "98" not in stdout and "99" not in stdout


def test_snapshot_defaults_to_ten_and_permits_zero(tmp_path: Path) -> None:
    write_rows(tmp_path / "session.jsonl", [{"t": index, "v": index} for index in range(12)])

    _, stdout, _, _ = run_cli(["--logs", str(tmp_path)])
    assert [row["time"] for row in rows_from_stdout(stdout)] == list(range(2, 12))

    code, stdout, _, _ = run_cli(["--logs", str(tmp_path), "--last", "0"])
    assert code == 0 and stdout == ""


def test_snapshot_handles_absent_files_and_directories(tmp_path: Path) -> None:
    code, stdout, stderr, _ = run_cli(["--logs", str(tmp_path / "missing")])
    assert (code, stdout, stderr) == (0, "", "")

    code, stdout, _, _ = run_cli(["--logs", str(tmp_path)])
    assert (code, stdout) == (0, "")


def test_snapshot_skips_bad_records_oversized_partial_and_projector_failures(tmp_path: Path) -> None:
    lines = [
        b"not json raw-secret\n",
        b"[1, 2, 3]\n",
        b'{"t": 1}\xff\n',
        b'{"t": NaN, "v": "nan"}\n',
        b'{"t": 2, "mode": "raise"}\n',
        b'{"t": 3, "mode": "none"}\n',
        b'{"t": 4, "mode": "badtime"}\n',
        b'{"t": 5, "v": "ok"}\n',
        b'{"t": 6' + b"x" * (MAXIMUM_RECORD_BYTES + 1) + b'}\n',
        b'{"t": 7, "v": "after-big"}\n',
        b'{"t": 8, "v": "partial"}',
    ]
    (tmp_path / "session.jsonl").write_bytes(b"".join(lines))

    def projector(source: str, raw: RawRow) -> RawRow | None:
        if raw.get("mode") == "raise":
            raise ValueError("secret-exception")
        if raw.get("mode") == "none":
            return None
        if raw.get("mode") == "badtime":
            return {"source": source, "time": "bad"}
        return fake_project(source, raw)

    code, stdout, stderr, _ = run_cli(["--logs", str(tmp_path)], projector=projector)

    assert code == 0
    assert [(row["time"], row["value"]) for row in rows_from_stdout(stdout)] == [(5, "ok"), (7, "after-big")]
    assert "raw-secret" not in stdout + stderr and "secret-exception" not in stdout + stderr


def test_snapshot_rejects_links_special_files_and_unsafe_directories(tmp_path: Path) -> None:
    outside = tmp_path / "outside.jsonl"
    write_rows(outside, [{"t": 1, "v": "outside"}])
    logs = tmp_path / "logs"
    logs.mkdir()
    write_rows(logs / "debug.jsonl", [{"t": 2, "v": "safe"}])
    (logs / "usage.jsonl").mkdir()
    try:
        os.symlink(outside, logs / "session.jsonl")
        os.link(outside, logs / "decisions.jsonl")
    except OSError as error:
        pytest.skip(f"links unavailable: {error}")

    assert [row["value"] for row in read_recent(logs, fake_project, 10)] == ["safe"]

    link_logs = tmp_path / "link-logs"
    try:
        os.symlink(logs, link_logs)
    except OSError:
        link_logs = None
    if link_logs is not None:
        assert read_recent(link_logs, fake_project, 10) == []

    if hasattr(os, "mkfifo"):
        fifo_logs = tmp_path / "fifo-logs"
        fifo_logs.mkdir()
        try:
            os.mkfifo(fifo_logs / "session.jsonl")
        except OSError:
            return
        assert read_recent(fifo_logs, fake_project, 10) == []


def test_follow_skips_baseline_and_streams_partial_append_once(tmp_path: Path) -> None:
    path = tmp_path / "session.jsonl"
    write_rows(path, [{"t": 1, "v": "old"}])
    follower = LogFollower(tmp_path, fake_project)
    try:
        assert poll_values(follower) == []
        with path.open("ab") as file:
            file.write(b'{"t": 2, "v": "new"}\n{"t": 3,')
        assert poll_values(follower) == ["new"]
        with path.open("ab") as file:
            file.write(b' "v": "split"}\n')
        assert poll_values(follower) == ["split"]
        assert poll_values(follower) == []
    finally:
        follower.close()


def test_follow_discards_partial_baseline_tail_until_newline(tmp_path: Path) -> None:
    path = tmp_path / "session.jsonl"
    path.write_bytes(b'{"t": 1, "v": "old"}\n{"t": 0')
    follower = LogFollower(tmp_path, fake_project)
    try:
        with path.open("ab") as file:
            file.write(b'}\n{"t": 2, "v": "fresh"}\n')
        assert poll_values(follower) == ["fresh"]
    finally:
        follower.close()


def test_follow_handles_rotation_truncation_and_truncate_regrow(tmp_path: Path) -> None:
    path = tmp_path / "usage.jsonl"
    write_rows(path, [{"t": 1, "v": "before"}])
    follower = LogFollower(tmp_path, fake_project)
    try:
        replacement = tmp_path / "next.jsonl"
        write_rows(replacement, [{"t": 2, "v": "rotated-1"}, {"t": 3, "v": "rotated-2"}])
        os.replace(replacement, path)
        assert poll_values(follower) == ["rotated-1", "rotated-2"]
        path.write_text("", encoding="utf-8")
        write_rows(path, [{"t": 4, "v": "short"}])
        assert poll_values(follower) == ["short"]
        long_row = {"t": 5, "v": "x" * 120}
        write_rows(path, [long_row, long_row, long_row])
        assert len(poll_values(follower)) == 3
        grown = [{"t": time_value, "v": f"r{time_value}"} for time_value in range(6, 26)]
        write_rows(path, grown)
        assert poll_values(follower) == [row["v"] for row in grown]
    finally:
        follower.close()


def test_follow_drains_rows_appended_to_old_file_before_rotation(tmp_path: Path) -> None:
    path = tmp_path / "session.jsonl"
    write_rows(path, [{"t": 1, "v": "before"}])
    follower = LogFollower(tmp_path, fake_project)
    try:
        with path.open("ab") as file:
            file.write(b'{"t": 2, "v": "tail"}\n')
        replacement = tmp_path / "next.jsonl"
        write_rows(replacement, [{"t": 3, "v": "rotated"}])
        os.replace(replacement, path)
        assert poll_values(follower) == ["tail", "rotated"]
    finally:
        follower.close()


def test_follow_resets_after_rewrite_past_saved_offset(tmp_path: Path) -> None:
    path = tmp_path / "usage.jsonl"
    first = {"t": 1, "v": "a" * 100}
    second = {"t": 2, "v": "b" * 100}
    write_rows(path, [first, second])
    follower = LogFollower(tmp_path, fake_project)
    try:
        rewritten_second = {"t": 3, "v": "c" * 100}
        fresh = {"t": 4, "v": "fresh"}
        write_rows(path, [first, rewritten_second, fresh])
        assert poll_values(follower) == ["a" * 100, "c" * 100, "fresh"]
    finally:
        follower.close()


def test_follow_discards_partial_record_after_rewrite_past_saved_offset(tmp_path: Path) -> None:
    path = tmp_path / "decisions.jsonl"
    first = {"t": 1, "v": "x" * 100}
    write_rows(path, [first])
    follower = LogFollower(tmp_path, fake_project)
    try:
        with path.open("ab") as file:
            file.write(b'{"t": 2, "v": "partial-tail"')
        assert poll_values(follower) == []
        rewritten_second = {"t": 3, "v": "fresh-" + "y" * 40}
        write_rows(path, [first, rewritten_second])
        assert poll_values(follower) == ["x" * 100, rewritten_second["v"]]
    finally:
        follower.close()


def test_follow_handles_oversized_line_and_unsafe_replacement(tmp_path: Path) -> None:
    path = tmp_path / "decisions.jsonl"
    write_rows(path, [{"t": 1, "v": "old"}])
    follower = LogFollower(tmp_path, fake_project)
    try:
        with path.open("ab") as file:
            file.write(b'{"t": 2, "v": "' + b"z" * (MAXIMUM_RECORD_BYTES + 5) + b'"}\n')
            file.write(b'{"t": 3, "v": "kept"}\n')
        assert poll_values(follower) == ["kept"]
        target = tmp_path / "target.jsonl"
        write_rows(target, [{"t": 4, "v": "target"}])
        path.unlink()
        try:
            os.symlink(target, path)
        except OSError:
            return
        assert poll_values(follower) == []
        path.unlink()
        write_rows(path, [{"t": 5, "v": "fresh"}])
        assert poll_values(follower) == ["fresh"]
    finally:
        follower.close()


def test_follow_poll_is_bounded_and_resumes(tmp_path: Path) -> None:
    path = tmp_path / "session.jsonl"
    write_rows(path, [{"t": 0, "v": "baseline"}])
    follower = LogFollower(tmp_path, fake_project)
    try:
        rows = [{"t": index, "v": f"row-{index}"} for index in range(20)]
        with path.open("ab") as file:
            for row in rows:
                file.write((json.dumps(row) + "\n").encode("utf-8"))
        collected: list[object] = []
        while True:
            batch = [row["value"] for row in follower.poll(maximum_bytes=100)]
            if not batch:
                break
            assert len(batch) < len(rows)
            collected.extend(batch)
        assert collected == [row["v"] for row in rows]
    finally:
        follower.close()


def test_cli_follow_picks_up_new_files_and_stops_after_seconds(tmp_path: Path) -> None:
    logs = tmp_path / "logs"
    clock = Clock()

    def create_file() -> None:
        if not logs.exists():
            logs.mkdir()
            write_rows(logs / "session.jsonl", [{"t": 1, "v": "created"}])

    clock.on_sleep = create_file
    code, stdout, stderr, _ = run_cli(["--logs", str(logs), "--follow", "--seconds", "0.3"], clock=clock)

    assert code == 0
    assert [row["value"] for row in rows_from_stdout(stdout)] == ["created"]
    assert "following" in stderr and "stopped" in stderr
    assert not (logs / "debug.active").exists()


def test_cli_rejects_invalid_options_without_raw_output() -> None:
    invalid = (
        ["--last", "-1"],
        ["--last", "10001"],
        ["--seconds", "0", "--follow"],
        ["--seconds", "nan", "--follow"],
        ["--seconds", "999999", "--follow"],
        ["--seconds", "1"],
        ["--unknown"],
        ["--logs", ""],
    )
    for arguments in invalid:
        code, stdout, stderr, _ = run_cli(arguments)
        assert code == 2 and stdout == ""
        assert stderr.strip() == "debug: invalid arguments"
