from __future__ import annotations

import pytest

from runtime import listener_health
from runtime.host import hold


class FailingActivation:
    def __init__(self, failure: Exception) -> None:
        self.failure = failure
        self.stop_calls = 0

    def stop(self) -> None:
        self.stop_calls += 1
        raise self.failure


class QuietActivation:
    def __init__(self) -> None:
        self.stop_calls = 0

    def stop(self) -> None:
        self.stop_calls += 1


class FailingLoopPlatform:
    def __init__(self, failure: Exception) -> None:
        self.failure = failure
        self.stop_calls = 0

    def CFRunLoopStop(self, loop: object) -> None:
        self.stop_calls += 1
        raise self.failure


class QuietLoopPlatform:
    def __init__(self) -> None:
        self.stop_calls = 0

    def CFRunLoopStop(self, loop: object) -> None:
        self.stop_calls += 1


def test_stop_activation_failure_reports_a_redacted_diagnostic(capsys: pytest.CaptureFixture[str]) -> None:
    activation = FailingActivation(RuntimeError("private /Users/someone/settings.json"))

    listener_health.stop_activation(activation)

    error = capsys.readouterr().err
    assert activation.stop_calls == 1
    assert error == f"warning: {listener_health.ACTIVATION_STOP_DIAGNOSTIC}: RuntimeError\n"
    assert "private" not in error and "settings.json" not in error


def test_stop_activation_failure_does_not_hide_an_existing_error(capsys: pytest.CaptureFixture[str]) -> None:
    activation = FailingActivation(OSError("private stop failure"))
    original = RuntimeError("activation failed")

    with pytest.raises(RuntimeError) as raised:
        try:
            raise original
        finally:
            listener_health.stop_activation(activation)

    assert raised.value is original
    assert capsys.readouterr().err == f"warning: {listener_health.ACTIVATION_STOP_DIAGNOSTIC}: OSError\n"


def test_successful_activation_stop_writes_no_diagnostic(capsys: pytest.CaptureFixture[str]) -> None:
    activation = QuietActivation()

    listener_health.stop_activation(activation)

    assert activation.stop_calls == 1
    assert capsys.readouterr().err == ""


def test_failed_run_loop_stop_reports_a_redacted_diagnostic(capsys: pytest.CaptureFixture[str]) -> None:
    gate = hold._RunLoopGate()
    platform = FailingLoopPlatform(OSError("private /Users/someone/loop.txt"))

    gate._call_run_loop_stop(platform, object())

    error = capsys.readouterr().err
    assert platform.stop_calls == 1
    assert error == f"warning: {hold.RUN_LOOP_STOP_DIAGNOSTIC}: OSError\n"
    assert "private" not in error and "loop.txt" not in error


def test_successful_run_loop_stop_writes_no_diagnostic(capsys: pytest.CaptureFixture[str]) -> None:
    gate = hold._RunLoopGate()
    platform = QuietLoopPlatform()

    gate._call_run_loop_stop(platform, object())

    assert platform.stop_calls == 1
    assert capsys.readouterr().err == ""
