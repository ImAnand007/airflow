from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace

import pytest

import transcription
from runtime import axtree, captureprobe, host, lang, speechmodel, unaided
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

    def __init__(self, language: str = "en", has_speech: bool = True) -> None:
        self.events: list[tuple[str, dict]] = []
        super().__init__(lang=language, overlay=False, on_event=lambda kind, data: self.events.append((kind, data)))
        self.has_speech, self.speech_loads = has_speech, 0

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
        if not self.has_speech:
            raise FileNotFoundError("no network")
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
    monkeypatch.setenv("AIRFLOW_PLANS", str(tmp_path / "plans.json"))
    monkeypatch.setattr(axtree, "make_reader", TrustedReader)
    monkeypatch.setattr(captureprobe, "start_watch", lambda *_: None)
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


def test_a_start_that_cannot_get_the_speech_model_still_takes_typed_commands_and_tries_again() -> None:
    service = NewcomersService(has_speech=False)

    service.build()

    try:
        assert service._built and isinstance(service.backend, speechmodel.Unheard)
        assert not speechmodel.can_listen(service, should_retry=False) and service.speech_loads == 1
        assert service.told("error") == [lang.warning_words("en", speechmodel.UNAVAILABLE_KEY)]

        service.has_speech = True

        assert speechmodel.can_listen(service, should_retry=True)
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
