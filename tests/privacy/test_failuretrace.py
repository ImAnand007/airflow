from __future__ import annotations

import json
import stat
from pathlib import Path

import pytest

from runtime import failuretrace
from runtime.actions import ParseError, parse_line

SECRET = "Clara"


@pytest.fixture
def log(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("AIRFLOW_LOGS", str(tmp_path / "logs"))
    return tmp_path / "logs" / failuretrace.LOG_NAME


def failure_of_a_line() -> ParseError:
    with pytest.raises(ParseError) as failure:
        parse_line(f"unknown {SECRET}")

    return failure.value


def test_a_failure_is_kept_with_its_class_its_places_and_its_guard_and_nothing_it_said(log: Path) -> None:
    error = failure_of_a_line()
    failuretrace.record("listening", error)

    entry = json.loads(log.read_text())

    assert set(entry) == {"time", "guard", "error", "frames"}
    assert (entry["guard"], entry["error"]) == ("listening", "ParseError")
    assert entry["frames"] and all(place.startswith("runtime.actions:") for place in entry["frames"])
    assert SECRET in str(error) and SECRET not in log.read_text()
    assert stat.S_IMODE(log.stat().st_mode) == 0o600


def test_code_that_is_not_ours_is_left_out(log: Path) -> None:
    with pytest.raises(json.JSONDecodeError) as failure:
        json.loads(SECRET)
    failuretrace.record("listening", failure.value)

    assert json.loads(log.read_text())["frames"] == []


def test_a_very_deep_failure_keeps_only_its_innermost_places(log: Path) -> None:
    namespace: dict[str, object] = {"__name__": "runtime.deep"}
    exec("def deep(left):\n    if not left:\n        raise RecursionError('deep')\n    deep(left - 1)\n", namespace)
    with pytest.raises(RecursionError) as failure:
        namespace["deep"](100)
    failuretrace.record("round", failure.value)

    frames = json.loads(log.read_text())["frames"]
    assert len(frames) == failuretrace.MOST_FRAMES and frames[-1] == "runtime.deep:3"


def test_recording_never_raises(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "file").write_text("")
    monkeypatch.setenv("AIRFLOW_LOGS", str(tmp_path / "file" / "logs"))

    class Strange(Exception):
        __traceback__ = property(lambda self: 1 / 0)

    failuretrace.record("listening", ValueError(SECRET))
    failuretrace.record("listening", Strange())


def test_the_last_failure_is_told_in_one_line(log: Path) -> None:
    assert failuretrace.last() == failuretrace.NOTHING_RECORDED

    failuretrace.record("listening", ValueError(SECRET))
    failuretrace.record("round", failure_of_a_line())
    told = failuretrace.last()

    assert "ParseError at runtime.actions:" in told and told.endswith("(round)")
    assert "\n" not in told and SECRET not in told


@pytest.mark.parametrize("broken", ["", "\n", "not json\n", "[]\n", '{"time": "x"}\n', '{"time": 1, "frames": 3}\n'])
def test_a_log_that_cannot_be_read_tells_of_no_failure(log: Path, broken: str) -> None:
    log.parent.mkdir()
    log.write_text(broken)

    assert failuretrace.last() == failuretrace.NOTHING_RECORDED
