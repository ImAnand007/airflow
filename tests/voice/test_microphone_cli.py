from __future__ import annotations

from collections.abc import Callable

import pytest

from runtime import __main__ as cli
from runtime.audio import MicrophoneUnavailable
from runtime.errors import BrainError
from runtime.listener_health import MICROPHONE_ERROR_MESSAGE


class FakeService:
    def __init__(self, *, emitted_error: str = "", raised_error: BaseException | None = None) -> None:
        self.on_event: Callable[[str, dict[str, object]], None] | None = None
        self.warnings: list[str] = []
        self.emitted_error = emitted_error
        self.raised_error = raised_error
        self.closed = 0

    def build(self) -> None:
        pass

    def run(self, source: object, once: bool = False) -> None:
        if self.emitted_error and self.on_event is not None:
            self.on_event("error", {"message": self.emitted_error})
        if self.raised_error is not None:
            raise self.raised_error

    def close(self) -> None:
        self.closed += 1


class ServiceCommandLine(cli.CommandLine):
    def __init__(self, argv: list[str], service: FakeService) -> None:
        super().__init__(argv)
        self.service = service

    def _load_preferences(self) -> None:
        pass

    def _make_service(self, on_event: Callable[[str, dict[str, object]], None]) -> object:
        self.service.on_event = on_event
        return self.service


def test_microphone_unavailable_is_reported_once_with_actionable_message(
    capsys: pytest.CaptureFixture[str],
) -> None:
    failure = MicrophoneUnavailable(MICROPHONE_ERROR_MESSAGE)
    service = FakeService(emitted_error=MICROPHONE_ERROR_MESSAGE, raised_error=failure)
    command = ServiceCommandLine(["--lang", "en"], service)

    code = command.run()

    error = capsys.readouterr().err
    assert code == 2
    assert error.count(MICROPHONE_ERROR_MESSAGE) == 1
    assert "System Settings > Privacy & Security > Microphone" in error
    assert "Traceback" not in error
    assert service.closed == 1


def test_microphone_unavailable_message_is_sanitized_at_the_cli_boundary(
    capsys: pytest.CaptureFixture[str],
) -> None:
    failure = MicrophoneUnavailable("device log /Users/someone/private.txt")
    service = FakeService(raised_error=failure)
    command = ServiceCommandLine(["--lang", "en"], service)

    code = command.run()

    error = capsys.readouterr().err
    assert code == 2
    assert error.count(MICROPHONE_ERROR_MESSAGE) == 1
    assert "private.txt" not in error
    assert "Traceback" not in error
    assert service.closed == 1


def test_permission_error_handling_is_preserved(
    capsys: pytest.CaptureFixture[str],
) -> None:
    message = "Accessibility permission is missing for this app"
    service = FakeService(emitted_error=message, raised_error=PermissionError(message))
    command = ServiceCommandLine(["--lang", "en"], service)

    code = command.run()

    error = capsys.readouterr().err
    assert code == 2
    assert error.count(message) == 1
    assert "Traceback" not in error
    assert service.closed == 1


def test_keyboard_interrupt_is_still_a_clean_exit(
    capsys: pytest.CaptureFixture[str],
) -> None:
    service = FakeService(raised_error=KeyboardInterrupt())
    command = ServiceCommandLine(["--lang", "en"], service)

    code = command.run()

    error = capsys.readouterr().err
    assert code == 0
    assert "Traceback" not in error
    assert service.closed == 1


def test_a_named_brain_that_is_not_there_ends_with_its_reason_and_no_traceback(
    capsys: pytest.CaptureFixture[str],
) -> None:
    service = FakeService(raised_error=BrainError("OPENROUTER_API_KEY is missing"))
    command = ServiceCommandLine(["--brain", "openrouter"], service)

    code = command.run()

    error = capsys.readouterr().err
    assert code == 2
    assert "OPENROUTER_API_KEY is missing" in error and "Traceback" not in error
    assert service.closed == 1
