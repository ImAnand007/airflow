"""The service tells the client, once, that always listening has no model to attribute speech."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from runtime.addressing import Addressing
from runtime.fast import config
from runtime.judge.local import LocalJudge
from runtime.service import Service
from tests.voice.test_addressing import MODEL_BACKEND, FakeJudge
from tests.voice.test_missing_hold import ActivationService, FakeKey


class AddressingService(ActivationService):
    """A service in always listening whose live command runner carries an addressing judge."""

    def __init__(self, judge: object | None = None, mode: str = "always") -> None:
        super().__init__(FakeKey(start_result=False), mode=mode)
        self.default_lang = "en"
        self.live = SimpleNamespace(deliberate=False, addressing=Addressing())
        self.live.addressing.set_judge(judge)


def warning_events(service: AddressingService) -> list[str]:
    return [data["message"] for kind, data in service.events if kind == "warning"]


@pytest.fixture(autouse=True)
def clear_the_process_guards():
    previous = Service._guards
    Service._guards = None
    yield
    Service._guards = previous


def test_always_listening_without_a_model_warns_once(monkeypatch) -> None:
    monkeypatch.setitem(config(), "listening", {"unattributed": "ignore"})
    service = AddressingService(judge=None)

    service._activation(True)
    service._activation(True)

    assert len(service.warnings) == 1
    assert "only the commands" in service.warnings[0]
    assert warning_events(service) == [service.warnings[0]]


def test_always_listening_with_a_local_only_judge_warns(monkeypatch) -> None:
    monkeypatch.setitem(config(), "listening", {"unattributed": "ignore"})
    service = AddressingService(judge=LocalJudge())

    service._activation(True)

    assert len(service.warnings) == 1
    assert warning_events(service) == [service.warnings[0]]


def test_always_listening_with_a_model_judge_does_not_warn() -> None:
    service = AddressingService(judge=FakeJudge(0.8, MODEL_BACKEND))

    service._activation(True)

    assert service.warnings == []
    assert warning_events(service) == []


def test_the_warning_is_not_raised_when_the_setting_acts_on_unattributed(monkeypatch) -> None:
    monkeypatch.setitem(config(), "listening", {"unattributed": "act"})
    service = AddressingService(judge=None)

    service._activation(True)

    assert service.warnings == []
    assert warning_events(service) == []


def test_the_warning_is_not_raised_outside_always_listening() -> None:
    service = AddressingService(judge=None, mode="wake")

    service._activation(True)

    assert service.warnings == []
    assert warning_events(service) == []
