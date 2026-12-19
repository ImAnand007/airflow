from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from runtime.activation import Activation, Settings
from runtime.service import ActivationUnavailable, Service


class FakeKey:
    def __init__(self, start_result: bool = True, start_error: Exception | None = None,
                 stop_error: Exception | None = None, on_start=None) -> None:
        self.held = False
        self.chord = False
        self.keycode = 61
        self.start_result = start_result
        self.start_error = start_error
        self.stop_error = stop_error
        self.on_start = on_start
        self.started = 0
        self.stopped = 0

    def start(self, timeout: float = 2.0) -> bool:
        self.started += 1
        if self.on_start is not None:
            self.on_start()
        if self.start_error is not None:
            raise self.start_error
        return self.start_result

    def stop(self) -> None:
        self.stopped += 1
        if self.stop_error is not None:
            raise self.stop_error


class ActivationService(Service):
    def __init__(self, key: FakeKey, mode: str = "hold") -> None:
        self.events: list[tuple[str, dict[str, Any]]] = []
        super().__init__(overlay=False, on_event=self._record, activation=Settings(mode=mode))
        self.key = key
        self.microphone_calls: list[object] = []
        self.activation_creations = 0
        self.live = SimpleNamespace(deliberate=False)
        self.second = None
        self.backend = None
        self.default_lang = "es"

    def _record(self, kind: str, data: dict[str, Any]) -> None:
        self.events.append((kind, dict(data)))

    def build(self) -> None:
        return None

    def _new_activation(self, settings: Settings) -> Activation:
        self.activation_creations += 1
        return Activation(settings, key=self.key)

    def _microphone(self, activation: object) -> object:
        self.microphone_calls.append(activation)
        raise AssertionError("the microphone must not be opened")


class SourceOpened(RuntimeError):
    pass


class GuardedSource:
    def __enter__(self) -> object:
        raise SourceOpened()

    def __exit__(self, *exc: object) -> bool:
        return False


def error_messages(service: ActivationService) -> list[str]:
    return [data["message"] for kind, data in service.events if kind == "error"]


def test_a_hold_activation_that_fails_to_start_refuses_before_the_microphone() -> None:
    key = FakeKey(start_result=False)
    service = ActivationService(key)

    with pytest.raises(ActivationUnavailable):
        service._listen(None, once=True)

    assert key.started == 1 and key.stopped == 1
    assert service.microphone_calls == []
    assert "Input Monitoring" in service.warnings[-1]
    assert "listening all the time" not in service.warnings[-1]
    assert error_messages(service) == [service.warnings[-1]]


def test_a_failing_stop_does_not_hide_the_activation_refusal() -> None:
    key = FakeKey(start_result=False, stop_error=RuntimeError("the watcher did not stop"))
    service = ActivationService(key)

    with pytest.raises(ActivationUnavailable):
        service._listen(None, once=True)

    assert key.stopped == 1
    assert service.microphone_calls == []
    assert "Input Monitoring" in error_messages(service)[-1]


def test_an_activation_start_error_becomes_a_typed_failure_without_personal_data() -> None:
    failure = RuntimeError("key log /Users/someone/private.txt")
    key = FakeKey(start_error=failure)
    service = ActivationService(key)

    with pytest.raises(ActivationUnavailable) as raised:
        service._listen(None, once=True)

    assert raised.value.__cause__ is failure
    assert "Input Monitoring" in str(raised.value)
    assert "private.txt" not in str(raised.value)
    assert all("private.txt" not in message for message in error_messages(service))
    assert key.stopped == 1 and service.microphone_calls == []


def test_stopping_while_the_activation_starts_closes_the_watcher_without_a_microphone() -> None:
    key = FakeKey()
    service = ActivationService(key)
    key.on_start = service._halt.set

    result = service._listen(None, once=True)

    assert result is None
    assert key.started == 1 and key.stopped == 1
    assert service.microphone_calls == []
    assert error_messages(service) == []


def test_always_mode_still_starts_without_holding_a_key() -> None:
    key = FakeKey(start_result=False)
    service = ActivationService(key, mode="always")

    activation = service._activation(True)

    assert activation is not None and activation.mode == "always"
    assert key.started == 0
    assert service.live.deliberate is False
    assert service.warnings == [] and error_messages(service) == []


def test_wake_mode_still_starts_without_holding_a_key() -> None:
    key = FakeKey(start_result=False)
    service = ActivationService(key, mode="wake")

    activation = service._activation(True)

    assert activation is not None and activation.mode == "wake"
    assert key.started == 0
    assert service.live.deliberate is True
    assert service.warnings == [] and error_messages(service) == []


def test_a_recording_from_a_file_keeps_listening_without_starting_activation() -> None:
    key = FakeKey(start_result=False)
    service = ActivationService(key)

    with pytest.raises(SourceOpened):
        service._listen(GuardedSource(), once=True)

    assert service.activation_creations == 0
    assert service.microphone_calls == []
    assert service.live.deliberate is True
    assert service.warnings == [] and error_messages(service) == []
