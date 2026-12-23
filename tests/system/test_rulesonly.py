from __future__ import annotations

import errno
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace

import pytest

import transcription
from runtime import axtree, captureprobe, failuretrace, host, lang, speechmodel, unaided, warmup
from runtime.live import LiveCommand
from runtime.safety import StopFlag
from runtime.service import Service
from tests.support.live_fakes import FakeReader

import action as selector


class TrustedReader(FakeReader):
    def trusted(self) -> bool:
        return True


class NewcomersService(Service):
    """A service on a Mac with no pack: only the parts that touch the system or a model are fakes."""

    def __init__(self, language: str = "en", failure: Exception | None = None) -> None:
        self.events: list[tuple[str, dict]] = []
        super().__init__(lang=language, overlay=False, on_event=lambda kind, data: self.events.append((kind, data)))
        self.failure, self.speech_loads = failure, 0

    def _install_guards(self) -> tuple[StopFlag, None]:
        return StopFlag(), None

    def _require_guards(self) -> None:
        return None

    def _selector_is_trained(self) -> bool:
        return False

    def _load_trigger(self) -> None:
        return None

    def _load_speech(self, language: str | None = None) -> object:
        self.speech_loads += 1
        if self.failure is not None:
            raise self.failure
        return object()

    def told(self, kind: str) -> list[str]:
        return [data["message"] for name, data in self.events if name == kind]


@pytest.fixture(autouse=True)
def clean_mac(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    for name in ("BRAIN", "CLOUD", "PLANNER", "REQUIRE_ACCOUNT_CHOICE"):
        monkeypatch.delenv(f"AIRFLOW_{name}", raising=False)
        monkeypatch.delenv(f"CHE_{name}", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("AIRFLOW_CLOUD", "0")
    monkeypatch.setenv("AIRFLOW_LOGS", str(tmp_path / "logs"))
    monkeypatch.setenv("AIRFLOW_PLANS", str(tmp_path / "plans.json"))
    monkeypatch.setattr(axtree, "make_reader", TrustedReader)
    monkeypatch.setattr(captureprobe, "start_watch", lambda *_: None)
    monkeypatch.setattr(warmup, "start", lambda steps: None)
    host.set_host(SimpleNamespace(voice=SimpleNamespace(speaker=lambda: None), screen=object()))
    yield
    host.set_host(None)


@pytest.mark.parametrize("language", ["es", "en"])
def test_a_mac_without_the_packs_starts_and_says_what_is_missing_and_what_works(language: str) -> None:
    service = NewcomersService(language)

    service.build()

    try:
        assert isinstance(service.live, LiveCommand) and service.live.cloud is None
        assert service.warnings == [lang.warning_words(language, unaided.ALONE_WARNING_KEY)]
    finally:
        service.close()


def test_a_mac_without_the_packs_uses_the_account_the_person_chose(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AIRFLOW_CLOUD", "1")
    monkeypatch.setenv("AIRFLOW_PLANNER", "ollama:some-model")
    service = NewcomersService()

    service.build()

    try:
        assert service.live.cloud is not None
        assert service.warnings == [lang.warning_words("en", unaided.WITH_PLANNER_WARNING_KEY)]
    finally:
        service.close()


def test_an_account_that_is_not_ready_is_not_told_as_one_that_was_not_chosen(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AIRFLOW_CLOUD", "1")
    monkeypatch.setenv("AIRFLOW_PLANNER", "nobody:some-model")
    service = NewcomersService()

    service.build()

    try:
        assert service.warnings == [lang.warning_words("en", "no_planner"),
                                    lang.warning_words("en", unaided.ALONE_WARNING_KEY)]
        assert "no account is chosen" not in service.warnings[-1]
    finally:
        service.close()


@pytest.mark.parametrize(("failure", "reason_key"), [
    (FileNotFoundError("no network"), speechmodel.UNAVAILABLE_KEY),
    (RuntimeError("Data processing error: the connection was closed"), speechmodel.UNAVAILABLE_KEY),
    (OSError(errno.ENOSPC, "No space left on device"), speechmodel.NO_SPACE_KEY),
    (RuntimeError("Data processing error: No space left on device (os error 28)"), speechmodel.NO_SPACE_KEY),
])
def test_a_download_that_fails_leaves_typed_commands_working_and_says_why(
        failure: Exception, reason_key: str, monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(transcription, "is_download_needed", lambda backend: True)
    service = NewcomersService(failure=failure)

    service.build()

    try:
        service.run(source=object(), once=True)

        assert service._built and isinstance(service.live, LiveCommand)
        assert service.told("error") == [lang.warning_words("en", reason_key)]
        assert str(failure) in capsys.readouterr().err
        assert type(failure).__name__ in failuretrace.last()
    finally:
        service.close()


def test_a_speech_model_that_is_here_and_does_not_load_still_fails_the_start(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(transcription, "is_download_needed", lambda backend: False)
    service = NewcomersService(failure=RuntimeError("damaged weights"))

    with pytest.raises(RuntimeError, match="damaged weights"):
        service.build()


def test_the_speech_model_is_tried_once_for_each_start_the_person_makes() -> None:
    service = NewcomersService(failure=FileNotFoundError("no network"))

    try:
        service.build()
        service.run(source=object(), once=True)
        assert service.speech_loads == 1

        service.run(source=object(), once=True)
        assert service.speech_loads == 2

        service.failure = None
        assert speechmodel.can_listen(service)
    finally:
        service.close()


def test_a_language_change_without_the_speech_model_says_so_in_the_new_language() -> None:
    service = NewcomersService(failure=FileNotFoundError("no network"))

    try:
        service.build()
        service.request_language("es")
        service.run(source=object(), once=True)

        assert service.lang == "es"
        assert service.told("error") == [lang.warning_words("es", speechmodel.UNAVAILABLE_KEY)]
    finally:
        service.close()


def test_the_download_of_the_speech_model_is_told_before_it_starts(monkeypatch: pytest.MonkeyPatch) -> None:
    service = Service(lang="es", overlay=False)
    monkeypatch.setattr(transcription, "is_download_needed", lambda backend: True)
    monkeypatch.setattr(transcription, "load", lambda language, backend: list(service.warnings))

    assert service._load_speech() == [lang.warning_words("es", speechmodel.DOWNLOAD_WARNING_KEY)]


def test_the_rules_alone_never_name_a_cloud_or_an_answer() -> None:
    brain = selector.make(is_trained=lambda: False)

    assert unaided.is_rules_only(brain) and brain.cloud is False
    assert list(brain.plan("en", "press save", None, [])) == []
