from __future__ import annotations

from collections.abc import Callable
from types import SimpleNamespace

import pytest

from runtime import __main__ as cli
from runtime.live import LiveReport
from runtime.planner import BrainError
from runtime.safety import StopFlag


@pytest.fixture(autouse=True)
def clear_cli_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("AIRFLOW_BRAIN", "CHE_BRAIN", "AIRFLOW_BASE_URL", "CHE_BASE_URL", "AIRFLOW_LOG", "CHE_LOG"):
        monkeypatch.delenv(name, raising=False)


class FakeReader:
    def trusted(self) -> bool:
        return True

    def prompt_trust(self) -> None:
        pass


class FakeLive:
    def start(self) -> None:
        pass

    def speech_started(self) -> None:
        pass

    def finish(self, text: str, language: str) -> object:
        return LiveReport(lang=language, transcript=text)


class RecordingCommandLine(cli.CommandLine):
    def __init__(self, argv: list[str], *, brain_error: BrainError | None = None) -> None:
        super().__init__(argv)
        self.preferences_loaded = 0
        self.reader_calls = 0
        self.brain_calls = 0
        self.service_runs = 0
        self.brain_error = brain_error

    def _load_preferences(self) -> None:
        self.preferences_loaded += 1

    def _make_reader(self) -> object:
        self.reader_calls += 1
        return FakeReader()

    def _make_brain(self) -> object:
        self.brain_calls += 1
        if self.brain_error is not None:
            raise self.brain_error
        return object()

    def _make_trigger(self) -> object:
        return object()

    def _make_confirmer(self) -> object:
        return object()

    def _text_guards(self) -> cli.TextGuards:
        if self.arguments.dry_run:
            return super()._text_guards()
        return cli.TextGuards(StopFlag(), None)

    def _make_executor(self, reader: object, confirmer: object, guards: cli.TextGuards) -> object:
        return object()

    def _make_session(self, brain: object, executor: object, reader: object) -> object:
        return SimpleNamespace(brain=brain, executor=executor, reader=reader)

    def _make_live(self, session: object, executor: object, trigger: object | None) -> object:
        return FakeLive()


class ServicePathCommandLine(RecordingCommandLine):
    def _run_service(self) -> int:
        self.service_runs += 1
        return 0


class FakeService:
    def __init__(self, *, emitted_error: str = "", raised_error: Exception | None = None) -> None:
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
        self.preferences_loaded = 0

    def _load_preferences(self) -> None:
        self.preferences_loaded += 1

    def _make_service(self, on_event: Callable[[str, dict[str, object]], None]) -> object:
        self.service.on_event = on_event
        return self.service


@pytest.mark.parametrize(
    "extra, environment",
    [
        ([], {}),
        (["--brain", "mlx"], {}),
        (["--brain", "local"], {}),
        (["--brain", "local"], {"AIRFLOW_BASE_URL": "http://127.0.0.1:8177/v1"}),
        (["--brain", "local"], {"CHE_BASE_URL": "http://localhost:8177/v1"}),
    ],
)
def test_dry_run_text_permits_local_brain_choices(
    extra: list[str],
    environment: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name, value in environment.items():
        monkeypatch.setenv(name, value)
    command = RecordingCommandLine(["--text", "open notes", "--lang", "en", "--dry-run", *extra])

    code = command.run()

    assert code == 0
    assert command.preferences_loaded == 1
    assert command.reader_calls == 1 and command.brain_calls == 1
    assert command.service_runs == 0


@pytest.mark.parametrize(
    "extra, environment",
    [
        (["--brain", "openrouter"], {}),
        ([], {"AIRFLOW_BRAIN": "openrouter"}),
        ([], {"CHE_BRAIN": "openrouter"}),
        (["--brain", "gemini"], {}),
        (["--brain", "openrouter"], {"AIRFLOW_BRAIN": "local"}),
        (["--brain", "local"], {"AIRFLOW_BASE_URL": "https://example.com/v1"}),
        (["--brain", "local"], {"CHE_BASE_URL": "http://192.168.1.10:8177/v1"}),
        (["--brain", "local"], {"AIRFLOW_BASE_URL": "http://localhost.example.com/v1"}),
        (["--brain", "local"], {"AIRFLOW_BASE_URL": "file:///tmp/local.sock"}),
    ],
)
def test_dry_run_text_blocks_remote_brain_choices(
    extra: list[str],
    environment: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    for name, value in environment.items():
        monkeypatch.setenv(name, value)
    command = RecordingCommandLine(["--text", "open notes", "--lang", "en", "--dry-run", *extra])

    code = command.run()

    error = capsys.readouterr().err
    assert code == 2
    assert "dry run" in error and "local" in error
    assert "openrouter" not in error and "gemini" not in error
    assert command.preferences_loaded == 1
    assert command.reader_calls == 0 and command.brain_calls == 0
    assert command.service_runs == 0


@pytest.mark.parametrize(
    "extra, environment",
    [
        (["--brain", "openrouter"], {}),
        ([], {"AIRFLOW_BRAIN": "openrouter"}),
        ([], {"CHE_BRAIN": "openrouter"}),
        (["--brain", "local"], {"AIRFLOW_BASE_URL": "https://example.com/v1"}),
    ],
)
def test_dry_run_service_path_blocks_remote_brain_choices(
    extra: list[str],
    environment: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    for name, value in environment.items():
        monkeypatch.setenv(name, value)
    command = ServicePathCommandLine(["--audio", "command.wav", "--dry-run", *extra])

    code = command.run()

    error = capsys.readouterr().err
    assert code == 2
    assert "dry run" in error
    assert command.preferences_loaded == 1
    assert command.service_runs == 0
    assert command.reader_calls == 0 and command.brain_calls == 0


def test_default_cli_report_hides_transcript_misfires_and_error_payloads(capsys: pytest.CaptureFixture[str]) -> None:
    report = LiveReport(
        lang="es",
        transcript="abrí la cuenta privada de Ana con clave tucan42",
        ms_first_action=12.0,
        ms_done=30.0,
        used_brain=True,
        brain_calls=[{"provider": "fake"}],
        cloud_calls=1,
        cost_usd=0.00123,
        misfires=['open_url "https://private.example/ana"', "@brain escribí mi clave tucan42"],
        error='open_url "https://private.example/ana" -> failed: "clave tucan42"',
    )

    cli.CommandLine(["--lang", "es"])._show_report(report)

    output = capsys.readouterr().out
    for secret in ("Ana", "tucan42", "private.example"):
        assert secret not in output
    assert "[es] (transcript hidden)" in output
    assert "first action: 12 ms" in output and "done: 30 ms" in output
    assert "brain calls 1" in output and "cloud $0.00123" in output
    assert "misfires" in output and "@brain" in output
    assert "-> failed" in output


def test_full_cli_report_keeps_words_only_when_explicitly_requested(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("AIRFLOW_LOG", "full")
    report = LiveReport(
        lang="es",
        transcript="abrí la cuenta privada de Ana con clave tucan42",
        misfires=['open_url "https://private.example/ana"'],
        error='open_url "https://private.example/ana" -> failed: "clave tucan42"',
    )

    cli.CommandLine(["--lang", "es"])._show_report(report)

    output = capsys.readouterr().out
    for text in ("Ana", "tucan42", "private.example"):
        assert text in output


def test_text_brain_error_is_redacted_at_the_cli_boundary(capsys: pytest.CaptureFixture[str]) -> None:
    raw = 'open_url "https://private.example/ana" -> failed: "clave tucan42"'
    command = RecordingCommandLine(["--text", "open notes", "--lang", "en"], brain_error=BrainError(raw))

    code = command.run()

    error = capsys.readouterr().err
    assert code == 2
    assert "brain:" in error and "-> failed" in error
    assert "private.example" not in error and "tucan42" not in error


def test_service_error_event_is_redacted_at_the_cli_boundary(capsys: pytest.CaptureFixture[str]) -> None:
    raw = 'failed at https://private.example/ana with "clave tucan42"'
    service = FakeService(emitted_error=raw)
    command = ServiceCommandLine(["--lang", "en"], service)

    code = command.run()

    error = capsys.readouterr().err
    assert code == 0 and service.closed == 1
    assert "error: failed at" in error
    assert "private.example" not in error and "tucan42" not in error


def test_activation_error_emitted_by_the_service_is_not_printed_twice(capsys: pytest.CaptureFixture[str]) -> None:
    message = (
        "the key to talk could not be watched. Allow Airflow in "
        "System Settings > Privacy & Security > Input Monitoring, then start again"
    )
    service = FakeService(emitted_error=message, raised_error=PermissionError(message))
    command = ServiceCommandLine(["--lang", "en"], service)

    code = command.run()

    error = capsys.readouterr().err
    assert code == 2
    assert error.count(message) == 1
    assert "Input Monitoring" in error
    assert service.closed == 1
