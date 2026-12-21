import os
import stat
from pathlib import Path

import pytest

from tests.system.test_debugfollow_helpers import Clock, run_cli, write_rows
from tools.debug.lease import (
    LEASE_TTL_SECONDS,
    LeaseConflict,
    LeaseLost,
    LeaseUnsafe,
    MarkerLease,
)


def test_live_creates_heartbeating_private_marker_and_removes_it(tmp_path: Path) -> None:
    clock = Clock()
    marker = tmp_path / "debug.active"
    observations: list[tuple[int, int, float]] = []

    def inspect() -> None:
        if marker.exists():
            entry = os.lstat(marker)
            observations.append((entry.st_size, stat.S_IMODE(entry.st_mode), entry.st_mtime))

    clock.on_sleep = inspect
    code, stdout, _, _ = run_cli(["--logs", str(tmp_path), "--live", "--seconds", "3.5"], clock=clock)

    assert code == 0 and stdout == "" and not marker.exists()
    assert observations and all(size == 0 for size, _, _ in observations)
    if os.name == "posix":
        assert all(mode == 0o600 for _, mode, _ in observations)
    start = min(mtime for _, _, mtime in observations)
    assert max(mtime for _, _, mtime in observations) >= start + 3.0


def test_live_reports_fresh_marker_conflict_and_keeps_it(tmp_path: Path) -> None:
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


def test_live_rejects_nonempty_stale_marker_without_modifying_it(tmp_path: Path) -> None:
    marker = tmp_path / "debug.active"
    marker.write_bytes(b"old")
    os.chmod(marker, 0o600)
    clock = Clock()
    os.utime(marker, (clock.now - LEASE_TTL_SECONDS, clock.now - LEASE_TTL_SECONDS))
    before = os.lstat(marker)

    code, stdout, stderr, _ = run_cli(["--logs", str(tmp_path), "--live", "--seconds", "0.1"], clock=clock)
    after = os.lstat(marker)

    assert code == 1 and stdout == "" and "unavailable or unsafe" in stderr
    assert marker.read_bytes() == b"old"
    assert (after.st_ino, after.st_mode, after.st_size) == (before.st_ino, before.st_mode, before.st_size)


def test_live_recovers_stale_empty_private_marker(tmp_path: Path) -> None:
    marker = tmp_path / "debug.active"
    marker.write_bytes(b"")
    os.chmod(marker, 0o600)
    clock = Clock()
    os.utime(marker, (clock.now - LEASE_TTL_SECONDS, clock.now - LEASE_TTL_SECONDS))

    code, _, stderr, _ = run_cli(["--logs", str(tmp_path), "--live", "--seconds", "0.1"], clock=clock)

    assert code == 0 and not marker.exists() and "following" in stderr


def test_live_rejects_unsafe_marker_directory(tmp_path: Path) -> None:
    marker = tmp_path / "debug.active"
    marker.mkdir()

    code, stdout, stderr, _ = run_cli(["--logs", str(tmp_path), "--live", "--seconds", "0.1"], clock=Clock())

    assert code == 1 and stdout == "" and marker.is_dir() and "unavailable or unsafe" in stderr


@pytest.mark.skipif(os.name != "posix", reason="POSIX directory permissions")
@pytest.mark.parametrize("mode", [0o770, 0o707])
def test_live_rejects_group_or_other_writable_directory(tmp_path: Path, mode: int) -> None:
    logs = tmp_path / "logs"
    logs.mkdir()
    os.chmod(logs, mode)
    try:
        code, stdout, stderr, _ = run_cli(["--logs", str(logs), "--live", "--seconds", "0.1"])
        assert code == 1 and stdout == "" and "unavailable or unsafe" in stderr
        assert not (logs / "debug.active").exists()
    finally:
        os.chmod(logs, 0o700)


def test_live_ctrl_c_and_lost_marker_cleanup_without_removing_replacement(tmp_path: Path) -> None:
    marker = tmp_path / "debug.active"
    clock = Clock()
    clock.should_interrupt = True
    code, _, stderr, _ = run_cli(["--logs", str(tmp_path), "--live", "--seconds", "10"], clock=clock)
    assert code == 0 and "stopped" in stderr and not marker.exists()

    def replace_marker() -> None:
        if marker.exists():
            marker.unlink()
            marker.write_bytes(b"replacement")
            os.chmod(marker, 0o600)

    clock = Clock()
    clock.on_sleep = replace_marker
    code, _, stderr, _ = run_cli(["--logs", str(tmp_path), "--live", "--seconds", "4"], clock=clock)
    assert code == 1 and "lost" in stderr and marker.read_bytes() == b"replacement"


def test_marker_lease_refresh_loss_and_ttl_boundary(tmp_path: Path) -> None:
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
    os.chmod(marker, 0o600)
    os.utime(marker, (clock.now - LEASE_TTL_SECONDS + 0.1, clock.now - LEASE_TTL_SECONDS + 0.1))
    competing = MarkerLease(tmp_path, clock.time)
    with pytest.raises(LeaseConflict):
        competing.acquire()
    os.utime(marker, (clock.now - LEASE_TTL_SECONDS, clock.now - LEASE_TTL_SECONDS))
    competing.acquire()
    competing.release()
    assert not marker.exists()
    marker.write_bytes(b"")
    os.chmod(marker, 0o600)
    os.utime(marker, (clock.now - LEASE_TTL_SECONDS, clock.now - LEASE_TTL_SECONDS))
    try:
        os.link(marker, tmp_path / "linked")
    except OSError:
        marker.unlink()
        return
    with pytest.raises(LeaseUnsafe):
        MarkerLease(tmp_path, clock.time).acquire()
    assert marker.exists()


@pytest.mark.skipif(os.name != "posix", reason="POSIX directory locking")
def test_marker_lease_holds_directory_lock_for_its_lifetime(tmp_path: Path) -> None:
    marker = tmp_path / "debug.active"
    clock = Clock()
    lease = MarkerLease(tmp_path, clock.time)
    lease.acquire()
    marker.unlink()
    competing = MarkerLease(tmp_path, clock.time)
    with pytest.raises(LeaseConflict):
        competing.acquire()
    lease.release()
    competing.acquire()
    assert marker.exists() and marker.stat().st_size == 0
    competing.release()
    assert not marker.exists()


@pytest.mark.skipif(os.name != "posix", reason="POSIX marker permissions")
def test_marker_lease_refresh_fails_closed_without_chmod(tmp_path: Path) -> None:
    marker = tmp_path / "debug.active"
    lease = MarkerLease(tmp_path, Clock().time)
    lease.acquire()
    os.chmod(marker, 0o644)
    with pytest.raises(LeaseLost):
        lease.refresh()
    lease.release()
    assert marker.exists() and stat.S_IMODE(os.lstat(marker).st_mode) == 0o644


def test_marker_lease_release_preserves_replacement_marker(tmp_path: Path) -> None:
    marker = tmp_path / "debug.active"
    lease = MarkerLease(tmp_path, Clock().time)
    lease.acquire()
    marker.unlink()
    marker.write_bytes(b"replacement")
    os.chmod(marker, 0o600)
    lease.release()
    assert marker.read_bytes() == b"replacement"


def test_marker_lease_removes_marker_when_stamping_fails(tmp_path: Path) -> None:
    marker = tmp_path / "debug.active"

    def failing_time() -> float:
        raise OSError("clock unavailable")

    def current_time() -> float:
        return 1000.0

    lease = MarkerLease(tmp_path, failing_time)
    with pytest.raises(LeaseUnsafe):
        lease.acquire()
    assert not marker.exists()

    retry = MarkerLease(tmp_path, current_time)
    retry.acquire()
    assert marker.exists() and marker.stat().st_size == 0
    retry.release()
    assert not marker.exists()
