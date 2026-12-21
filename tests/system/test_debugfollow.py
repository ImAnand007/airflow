import io
import json
import os
import stat

import pytest

from tools.debug.__main__ import Runtime, main
from tools.debug.lease import LEASE_TTL_SECONDS, LeaseConflict, LeaseLost, LeaseUnsafe, MarkerLease
from tools.debug.reader import MAXIMUM_RECORD_BYTES, LogFollower, read_recent


def fake_project(source, row):
    return {"source": source, "time": row["t"], "value": row.get("v")}
def write_rows(path, rows):
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
class Clock:
    def __init__(self):
        self.now = 1000.0
        self.on_sleep = None
        self.should_interrupt = False
    def time(self):
        return self.now
    def sleep(self, seconds):
        if self.should_interrupt:
            raise KeyboardInterrupt
        self.now += seconds
        if self.on_sleep is not None:
            self.on_sleep()
def run_cli(arguments, projector=fake_project, clock=None):
    clock = clock or Clock()
    stdout, stderr = io.StringIO(), io.StringIO()
    runtime = Runtime(stdout, stderr, clock.time, clock.sleep)
    code = main(arguments, projector=projector, runtime=runtime)
    return code, stdout.getvalue(), stderr.getvalue(), clock
def rows_from_stdout(stdout):
    return [json.loads(line) for line in stdout.splitlines()]
def poll_values(follower):
    return [row["value"] for row in follower.poll()]
def test_snapshot_merges_last_rows_chronologically_and_ignores_other_files(tmp_path):
    write_rows(tmp_path / "session.jsonl", [{"t": 30, "v": "s1"}, {"t": 10, "v": "s2"}])
    write_rows(tmp_path / "usage.jsonl", [{"t": 20, "v": "u1"}])
    write_rows(tmp_path / "decisions.jsonl", [{"t": 40, "v": "d1"}])
    write_rows(tmp_path / "other.jsonl", [{"t": 99, "v": "ignored"}])
    write_rows(tmp_path / "session.jsonl.1", [{"t": 98, "v": "ignored"}])
    code, stdout, stderr, _ = run_cli(["--logs", str(tmp_path), "--last", "3"])
    assert code == 0 and stderr == ""
    assert [(row["time"], row["value"]) for row in rows_from_stdout(stdout)] == [
        (20, "u1"), (30, "s1"), (40, "d1")]
    assert "ignored" not in stdout and "98" not in stdout and "99" not in stdout
def test_snapshot_defaults_to_ten_and_permits_zero(tmp_path):
    write_rows(tmp_path / "session.jsonl", [{"t": index, "v": index} for index in range(12)])
    _, stdout, _, _ = run_cli(["--logs", str(tmp_path)])
    assert [row["time"] for row in rows_from_stdout(stdout)] == list(range(2, 12))
    code, stdout, _, _ = run_cli(["--logs", str(tmp_path), "--last", "0"])
    assert code == 0 and stdout == ""
def test_snapshot_handles_absent_files_and_directories(tmp_path):
    code, stdout, stderr, _ = run_cli(["--logs", str(tmp_path / "missing")])
    assert (code, stdout, stderr) == (0, "", "")
    code, stdout, _, _ = run_cli(["--logs", str(tmp_path)])
    assert (code, stdout) == (0, "")
def test_snapshot_skips_bad_records_oversized_partial_and_projector_failures(tmp_path):
    lines = [
        b"not json raw-secret\n",
        b'[1, 2, 3]\n',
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
    def projector(source, row):
        if row.get("mode") == "raise":
            raise ValueError("secret-exception")
        if row.get("mode") == "none":
            return None
        if row.get("mode") == "badtime":
            return {"source": source, "time": "bad"}
        return fake_project(source, row)
    code, stdout, stderr, _ = run_cli(["--logs", str(tmp_path)], projector=projector)
    assert code == 0
    assert [(row["time"], row["value"]) for row in rows_from_stdout(stdout)] == [(5, "ok"), (7, "after-big")]
    assert "raw-secret" not in stdout + stderr and "secret-exception" not in stdout + stderr
def test_snapshot_rejects_links_special_files_and_unsafe_directories(tmp_path):
    outside = tmp_path / "outside.jsonl"
    write_rows(outside, [{"t": 1, "v": "outside"}])
    logs = tmp_path / "logs"
    logs.mkdir()
    write_rows(logs / "debug.jsonl", [{"t": 2, "v": "safe"}])
    (logs / "usage.jsonl").mkdir()
    try:
        os.symlink(outside, logs / "session.jsonl")
        os.link(outside, logs / "decisions.jsonl")
    except OSError:
        pass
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
def test_follow_skips_baseline_and_streams_partial_append_once(tmp_path):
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
def test_follow_discards_partial_baseline_tail_until_newline(tmp_path):
    path = tmp_path / "session.jsonl"
    path.write_bytes(b'{"t": 1, "v": "old"}\n{"t": 0')
    follower = LogFollower(tmp_path, fake_project)
    try:
        with path.open("ab") as file:
            file.write(b'}\n{"t": 2, "v": "fresh"}\n')
        assert poll_values(follower) == ["fresh"]
    finally:
        follower.close()
def test_follow_handles_rotation_truncation_and_truncate_regrow(tmp_path):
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
def test_follow_handles_oversized_line_and_unsafe_replacement(tmp_path):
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
def test_cli_follow_picks_up_new_files_and_stops_after_seconds(tmp_path):
    logs = tmp_path / "logs"
    clock = Clock()
    def create_file():
        if not logs.exists():
            logs.mkdir()
            write_rows(logs / "session.jsonl", [{"t": 1, "v": "created"}])
    clock.on_sleep = create_file
    code, stdout, stderr, _ = run_cli(["--logs", str(logs), "--follow", "--seconds", "0.3"], clock=clock)
    assert code == 0
    assert [row["value"] for row in rows_from_stdout(stdout)] == ["created"]
    assert "following" in stderr and "stopped" in stderr
    assert not (logs / "debug.active").exists()
def test_cli_rejects_invalid_options_without_raw_output():
    invalid = (["--last", "-1"], ["--last", "10001"], ["--seconds", "0", "--follow"],
               ["--seconds", "nan", "--follow"], ["--seconds", "999999", "--follow"],
               ["--seconds", "1"], ["--unknown"], ["--logs", ""])
    for arguments in invalid:
        code, stdout, stderr, _ = run_cli(arguments)
        assert code == 2 and stdout == ""
        assert stderr.strip() == "debug: invalid arguments"
def test_live_creates_heartbeating_private_marker_and_removes_it(tmp_path):
    clock = Clock()
    marker = tmp_path / "debug.active"
    observations = []
    def inspect():
        if marker.exists():
            entry = os.lstat(marker)
            observations.append((entry.st_size, stat.S_IMODE(entry.st_mode), entry.st_mtime))
    clock.on_sleep = inspect
    code, stdout, _, _ = run_cli(["--logs", str(tmp_path), "--live", "--seconds", "3.5"], clock=clock)
    assert code == 0 and stdout == "" and not marker.exists()
    assert observations and all(size == 0 and mode == 0o600 for size, mode, _ in observations)
    start = min(mtime for _, _, mtime in observations)
    assert max(mtime for _, _, mtime in observations) >= start + 3.0
def test_live_reports_fresh_marker_conflict_and_keeps_it(tmp_path):
    marker = tmp_path / "debug.active"
    marker.write_bytes(b"")
    os.chmod(marker, 0o600)
    write_rows(tmp_path / "session.jsonl", [{"t": 1, "v": "old"}])
    clock = Clock()
    os.utime(marker, (clock.now - 1, clock.now - 1))
    before = os.lstat(marker).st_ino
    code, stdout, stderr, _ = run_cli(["--logs", str(tmp_path), "--live", "--seconds", "1"], clock=clock)
    assert code == 1 and stdout == "" and "another live debug session" in stderr
    assert marker.exists() and os.lstat(marker).st_ino == before
def test_live_recovers_stale_marker_and_rejects_unsafe_marker(tmp_path):
    marker = tmp_path / "debug.active"
    marker.write_bytes(b"old")
    clock = Clock()
    os.utime(marker, (clock.now - LEASE_TTL_SECONDS, clock.now - LEASE_TTL_SECONDS))
    code, _, _, _ = run_cli(["--logs", str(tmp_path), "--live", "--seconds", "0.1"], clock=clock)
    assert code == 0 and not marker.exists()
    marker.mkdir()
    code, stdout, stderr, _ = run_cli(["--logs", str(tmp_path), "--live", "--seconds", "0.1"], clock=Clock())
    assert code == 1 and stdout == "" and marker.is_dir() and "unavailable or unsafe" in stderr
def test_live_ctrl_c_and_lost_marker_cleanup_without_removing_replacement(tmp_path):
    marker = tmp_path / "debug.active"
    clock = Clock()
    clock.should_interrupt = True
    code, _, stderr, _ = run_cli(["--logs", str(tmp_path), "--live", "--seconds", "10"], clock=clock)
    assert code == 0 and "stopped" in stderr and not marker.exists()
    def replace_marker():
        if marker.exists():
            marker.unlink()
            marker.write_bytes(b"replacement")
            os.chmod(marker, 0o600)
    clock = Clock()
    clock.on_sleep = replace_marker
    code, _, stderr, _ = run_cli(["--logs", str(tmp_path), "--live", "--seconds", "4"], clock=clock)
    assert code == 1 and "lost" in stderr and marker.read_bytes() == b"replacement"
def test_marker_lease_refresh_loss_and_ttl_boundary(tmp_path):
    marker = tmp_path / "debug.active"
    clock = Clock()
    lease = MarkerLease(tmp_path, clock.time)
    lease.acquire()
    assert os.lstat(marker).st_mtime == pytest.approx(clock.now)
    clock.now += 3
    lease.refresh()
    assert os.lstat(marker).st_mtime == pytest.approx(clock.now)
    marker.unlink()
    with pytest.raises(LeaseLost):
        lease.refresh()
    lease.release()
    marker.write_bytes(b"")
    os.utime(marker, (clock.now - LEASE_TTL_SECONDS + 0.1, clock.now - LEASE_TTL_SECONDS + 0.1))
    competing = MarkerLease(tmp_path, clock.time)
    with pytest.raises(LeaseConflict):
        competing.acquire()
    os.utime(marker, (clock.now - LEASE_TTL_SECONDS, clock.now - LEASE_TTL_SECONDS))
    competing.acquire()
    competing.release()
    assert not marker.exists()
    marker.write_bytes(b"")
    os.utime(marker, (clock.now - LEASE_TTL_SECONDS, clock.now - LEASE_TTL_SECONDS))
    try:
        os.link(marker, tmp_path / "linked")
    except OSError:
        marker.unlink()
        return
    with pytest.raises(LeaseUnsafe):
        MarkerLease(tmp_path, clock.time).acquire()
    assert marker.exists()
