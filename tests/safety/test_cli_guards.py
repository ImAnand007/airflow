from __future__ import annotations

from collections.abc import Callable
from types import SimpleNamespace

import pytest

from runtime import __main__ as cli
from runtime.safety import StopFlag
from runtime.stop import GuardSet, GuardStop


class FakeWatcher:
    def __init__(self, is_healthy: bool = True) -> None:
        self.is_healthy = is_healthy


class FakeReader:
    def __init__(self, is_trusted: bool = True) -> None:
        self.is_trusted = is_trusted
        self.was_prompted = False

    def trusted(self) -> bool:
        return self.is_trusted

    def prompt_trust(self) -> None:
        self.was_prompted = True


class FakeExecutor:
    def __init__(self, reader: object, confirmer: object, guards: cli.TextGuards, is_dry_run: bool) -> None:
        self.reader = reader
        self.confirmer = confirmer
        self.stop = guards.stop
        self.takeover = guards.takeover
        self.is_dry_run = is_dry_run


class FakeLive:
    def __init__(self, executor: object, trigger: object | None, report: object) -> None:
        self.executor = executor
        self.trigger = trigger
        self.report = report
        self.started = False
        self.deliberate = False
        self.has_looked = False
        self.finished: tuple[str, str] | None = None

    def start(self) -> None:
        self.started = True

    def speech_started(self) -> None:
        self.has_looked = self.started

    def finish(self, text: str, language: str) -> object:
        self.finished = (text, language)
        return self.report


def healthy_guards(stop: StopFlag | None = None) -> GuardSet:
    return GuardSet(stop if stop is not None else GuardStop(), FakeWatcher(), FakeWatcher())


class FakeCommandLine(cli.CommandLine):
    def __init__(self, argv: list[str], guards: GuardSet | None = None,
                 install: Callable[[], GuardSet | None] | None = None) -> None:
        super().__init__(argv)
        self.guard_set = guards if guards is not None else healthy_guards()
        self.install = install
        self.install_calls = 0
        self.executors: list[FakeExecutor] = []
        self.lives: list[FakeLive] = []
        self.reports: list[object] = []
        self.connected: list[str] = []
        self.preferences_loaded = 0
        self.doctor_calls = 0
        self.service_runs = 0

    def _load_preferences(self) -> None:
        self.preferences_loaded += 1

    def _make_reader(self) -> object:
        return FakeReader()

    def _make_brain(self) -> object:
        return object()

    def _make_trigger(self) -> object:
        return object()

    def _make_confirmer(self) -> object:
        return object()

    def _install_guards(self) -> GuardSet | None:
        self.install_calls += 1
        if self.install is not None:
            return self.install()
        return self.guard_set

    def _make_executor(self, reader: object, confirmer: object, guards: cli.TextGuards) -> object:
        executor = FakeExecutor(reader, confirmer, guards, self.arguments.dry_run)
        self.executors.append(executor)
        return executor

    def _make_session(self, brain: object, executor: object, reader: object) -> object:
        return SimpleNamespace(brain=brain, ex=executor, reader=reader)

    def _make_live(self, session: object, executor: object, trigger: object | None) -> object:
        live = FakeLive(executor, trigger, object())
        self.lives.append(live)
        return live

    def _connect_planner(self, live: object, language: str) -> None:
        self.connected.append(language)

    def _show_report(self, report: object) -> None:
        self.reports.append(report)

    def _doctor(self) -> int:
        self.doctor_calls += 1
        return 0

    def _run_service(self) -> int:
        self.service_runs += 1
        return 0


def test_text_command_refuses_to_run_when_the_takeover_guard_is_missing(capsys: pytest.CaptureFixture[str]) -> None:
    warning = "the stop-on-user-input watcher could not be installed"
    guards = GuardSet(GuardStop(), FakeWatcher(), None, [warning])
    command = FakeCommandLine(["--text", "open notes", "--lang", "en"], guards=guards)

    code = command.run()

    assert code == 2
    assert warning in capsys.readouterr().err
    assert command.install_calls == 1
    assert command.executors == [] and command.lives == []


def test_text_command_refuses_to_run_when_the_escape_guard_is_missing(capsys: pytest.CaptureFixture[str]) -> None:
    warning = "the double-Escape stop key could not be installed"
    guards = GuardSet(GuardStop(), FakeWatcher(False), FakeWatcher(), [warning])
    command = FakeCommandLine(["--text", "open notes", "--lang", "en"], guards=guards)

    code = command.run()

    assert code == 2
    assert warning in capsys.readouterr().err
    assert command.executors == [] and command.lives == []


def test_text_command_refuses_to_run_when_no_guards_can_be_installed(capsys: pytest.CaptureFixture[str]) -> None:
    command = FakeCommandLine(["--text", "open notes", "--lang", "en"], install=lambda: None)

    code = command.run()

    assert code == 2
    assert "cannot act without its guards" in capsys.readouterr().err
    assert command.executors == [] and command.lives == []


def test_text_command_passes_both_guards_into_the_executor() -> None:
    guards = healthy_guards()
    command = FakeCommandLine(["--text", "open notes", "--lang", "en"], guards=guards)

    code = command.run()

    assert code == 0
    assert len(command.executors) == 1
    executor = command.executors[0]
    assert executor.stop is guards.stop
    assert executor.takeover is guards.takeover
    assert not executor.is_dry_run
    assert len(command.lives) == 1
    assert command.lives[0].started
    assert command.lives[0].finished == ("open notes", "en")
    assert command.connected == ["en"]


def test_a_typed_command_is_addressed_on_purpose_and_reads_what_is_in_front_as_a_spoken_one() -> None:
    command = FakeCommandLine(["--text", "open notes", "--lang", "en"])

    command.run()

    assert command.lives[0].deliberate and command.lives[0].has_looked


def test_dry_run_text_command_never_installs_event_taps() -> None:
    command = FakeCommandLine(["--text", "open notes", "--lang", "en", "--dry-run"],
                              install=lambda: pytest.fail("dry run installed event taps"))

    code = command.run()

    assert code == 0
    assert command.install_calls == 0
    assert len(command.executors) == 1
    executor = command.executors[0]
    assert executor.is_dry_run
    assert type(executor.stop) is StopFlag
    assert executor.takeover is None


def test_text_command_does_not_clear_a_permanently_lost_stop_flag() -> None:
    stop = GuardStop()
    stop.lose_guard()
    command = FakeCommandLine(["--text", "open notes", "--lang", "en"], guards=healthy_guards(stop))

    code = command.run()

    assert code == 0
    assert command.executors[0].stop is stop
    assert stop.is_set()


def test_doctor_never_installs_event_taps() -> None:
    install = lambda: pytest.fail("doctor installed event taps")
    command = FakeCommandLine(["--doctor"], install=install)

    code = command.run()

    assert code == 0
    assert command.doctor_calls == 1
    assert command.install_calls == 0
    assert command.preferences_loaded == 0


@pytest.mark.parametrize("typed", ["", "  "])
def test_a_typed_command_with_no_words_never_opens_the_microphone(typed: str) -> None:
    with pytest.raises(SystemExit) as ended:
        FakeCommandLine(["--text", typed]).run()

    assert ended.value.code == 2


def test_audio_command_leaves_execution_to_the_service() -> None:
    command = FakeCommandLine(["--audio", "command.wav", "--lang", "en"],
                              install=lambda: pytest.fail("audio installed CLI guards"))

    code = command.run()

    assert code == 0
    assert command.service_runs == 1
    assert command.install_calls == 0
    assert command.executors == [] and command.lives == []


def test_a_typed_command_may_use_the_account_unless_it_is_a_dry_run_or_names_its_brain(
        monkeypatch: pytest.MonkeyPatch) -> None:
    from runtime.intelligence import connection

    connected: list[str] = []
    monkeypatch.delenv("AIRFLOW_BRAIN", raising=False)
    monkeypatch.delenv("CHE_BRAIN", raising=False)
    monkeypatch.setattr(connection, "configure", lambda live, automatic, warn, language: connected.append(language()))

    for extra in ([], ["--dry-run"], ["--brain", "local"], ["--brain", "mlx"]):
        cli.CommandLine(["--text", "open notes", *extra])._connect_planner(object(), "en")

    assert connected == ["en"]


class WarnedService:
    warnings = ["what is missing"]

    def __init__(self) -> None:
        self.runs = 0

    def build(self) -> None:
        return None

    def run(self, source: object, once: bool) -> None:
        self.runs += 1

    def close(self) -> None:
        return None


class ServiceCommandLine(cli.CommandLine):
    def __init__(self, service: WarnedService) -> None:
        super().__init__([])
        self.service = service

    def _make_service(self, on_event: Callable[[str, dict[str, object]], None]) -> WarnedService:
        on_event("warning", {"message": "told while it loads"})
        return self.service


def test_what_a_start_lacks_is_printed_in_the_terminal(capsys: pytest.CaptureFixture[str]) -> None:
    service = WarnedService()

    assert ServiceCommandLine(service)._run_service() == 0

    printed = capsys.readouterr().err
    assert "warning: what is missing" in printed and "warning: told while it loads" in printed
    assert service.runs == 1
