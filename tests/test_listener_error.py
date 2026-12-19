from __future__ import annotations

import threading
from collections.abc import Callable, Iterator
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from runtime.activation import Settings
from runtime.audio import CHUNK, MicrophoneUnavailable
from runtime.service import ACTIVATION_ERROR_MESSAGE, MICROPHONE_ERROR_MESSAGE, ActivationUnavailable, Service


class FakeActivation:
    def __init__(self) -> None:
        self.mode = "hold"
        self.lost = False
        self.keycode = 61
        self.open = False
        self.cancelled = False
        self.stop_calls = 0

    def start(self) -> bool:
        return True

    def stop(self) -> None:
        self.stop_calls += 1

    def text(self, text: str, lang: str) -> str:
        return text


class FakePointing:
    def end(self) -> None:
        pass


class FakeLive:
    def __init__(self) -> None:
        self.deliberate = False
        self.ex = SimpleNamespace(stop=threading.Event())
        self.pointing = FakePointing()

    def notify(self, kind: str, **fields: object) -> None:
        pass

    def cancel(self) -> None:
        pass


class ListenerService(Service):
    def __init__(self) -> None:
        self.events: list[tuple[str, dict[str, Any]]] = []
        super().__init__(overlay=False, on_event=self._record, activation=Settings(mode="hold"))
        self.activation = FakeActivation()
        self.construction_error: Exception | None = None
        self.microphone_calls: list[object] = []
        self.source: object = None
        self.live = FakeLive()
        self.second = None
        self.backend = None
        self.default_lang = "es"

    def _record(self, kind: str, data: dict[str, Any]) -> None:
        self.events.append((kind, dict(data)))

    def build(self) -> None:
        return None

    def _is_guarded(self) -> bool:
        return True

    def _new_activation(self, settings: Settings) -> FakeActivation:
        if self.construction_error is not None:
            raise self.construction_error
        return self.activation

    def _microphone(self, activation: object) -> object:
        self.microphone_calls.append(activation)
        return self.source


class TrackedSource:
    def __init__(self) -> None:
        self.entered = 0
        self.exited = 0

    def __enter__(self) -> TrackedSource:
        self.entered += 1
        return self

    def __exit__(self, *exc: object) -> bool:
        self.exited += 1
        return False


class LosingSource(TrackedSource):
    def __init__(self, activation: FakeActivation) -> None:
        super().__init__()
        self.activation = activation

    def __iter__(self) -> Iterator[np.ndarray]:
        yield np.zeros(CHUNK, dtype=np.float32)
        self.activation.lost = True
        yield np.zeros(CHUNK, dtype=np.float32)


class FailingSource(TrackedSource):
    def __init__(self, failure: Exception, on_iterate: Callable[[], None] | None = None) -> None:
        super().__init__()
        self.failure = failure
        self.on_iterate = on_iterate

    def __iter__(self) -> Iterator[np.ndarray]:
        if self.on_iterate is not None:
            self.on_iterate()
        raise self.failure


def error_messages(service: ListenerService) -> list[str]:
    return [data["message"] for kind, data in service.events if kind == "error"]


def test_activation_construction_error_is_refused_without_leaking_raw_error() -> None:
    failure = RuntimeError("settings /Users/someone/private.json")
    service = ListenerService()
    service.construction_error = failure

    with pytest.raises(ActivationUnavailable) as raised:
        service._listen(None, once=True)

    assert raised.value.__cause__ is failure
    assert str(raised.value) == ACTIVATION_ERROR_MESSAGE
    assert "Input Monitoring" in str(raised.value)
    assert "private.json" not in str(raised.value)
    assert service.microphone_calls == []
    assert service.activation.stop_calls == 0
    assert service.warnings == [ACTIVATION_ERROR_MESSAGE]
    assert error_messages(service) == [ACTIVATION_ERROR_MESSAGE]


def test_started_listener_does_not_overwrite_activation_guidance_with_generic_error() -> None:
    service = ListenerService()
    service.construction_error = RuntimeError("settings /Users/someone/private.json")

    try:
        service.start()
        thread = service._thread
        assert thread is not None
        thread.join(5)
        assert not thread.is_alive()
    finally:
        service.close()

    errors = error_messages(service)
    assert errors == [ACTIVATION_ERROR_MESSAGE]
    assert "Input Monitoring" in errors[0]


def test_activation_loss_after_startup_stops_listening_aborts_command_and_releases_microphone() -> None:
    service = ListenerService()
    source = LosingSource(service.activation)
    service.source = source

    with pytest.raises(ActivationUnavailable) as raised:
        service._listen(None, once=True)

    assert str(raised.value) == ACTIVATION_ERROR_MESSAGE
    assert service.microphone_calls == [service.activation]
    assert source.entered == 1 and source.exited == 1
    assert service.activation.stop_calls == 1
    assert service.live.ex.stop.is_set()
    assert service.warnings == [ACTIVATION_ERROR_MESSAGE]
    assert error_messages(service) == [ACTIVATION_ERROR_MESSAGE]


def test_held_microphone_failure_on_activation_loss_refuses_with_activation_guidance() -> None:
    service = ListenerService()

    def mark_lost() -> None:
        service.activation.lost = True

    failure = MicrophoneUnavailable("device log /Users/someone/private.txt")
    source = FailingSource(failure, on_iterate=mark_lost)
    service.source = source

    with pytest.raises(ActivationUnavailable) as raised:
        service._listen(None, once=True)

    assert raised.value.__cause__ is failure
    assert str(raised.value) == ACTIVATION_ERROR_MESSAGE
    assert "private.txt" not in str(raised.value)
    assert source.entered == 1 and source.exited == 1
    assert service.activation.stop_calls == 1
    assert service.live.ex.stop.is_set()
    assert service.warnings == [ACTIVATION_ERROR_MESSAGE]
    assert error_messages(service) == [ACTIVATION_ERROR_MESSAGE]


def test_microphone_device_failure_without_loss_reports_one_redacted_actionable_error() -> None:
    service = ListenerService()
    failure = MicrophoneUnavailable("device log /Users/someone/private.txt")
    source = FailingSource(failure)
    service.source = source

    with pytest.raises(MicrophoneUnavailable) as raised:
        service._listen(None, once=True)

    assert raised.value.__cause__ is failure
    assert str(raised.value) == MICROPHONE_ERROR_MESSAGE
    assert "Microphone" in str(raised.value)
    assert "private.txt" not in str(raised.value)
    assert source.entered == 1 and source.exited == 1
    assert service.activation.stop_calls == 1
    assert service.live.ex.stop.is_set()
    assert service.warnings == [MICROPHONE_ERROR_MESSAGE]
    assert error_messages(service) == [MICROPHONE_ERROR_MESSAGE]


def test_started_listener_does_not_add_generic_error_after_microphone_message() -> None:
    service = ListenerService()
    service.source = FailingSource(MicrophoneUnavailable("device log /Users/someone/private.txt"))

    try:
        service.start()
        thread = service._thread
        assert thread is not None
        thread.join(5)
        assert not thread.is_alive()
    finally:
        service.close()

    errors = error_messages(service)
    assert errors == [MICROPHONE_ERROR_MESSAGE]
    assert all("private.txt" not in message for message in errors)


def test_microphone_failure_uses_the_shared_audio_exception_type() -> None:
    from runtime.heldmic import MicrophoneUnavailable as HeldMicrophoneUnavailable

    assert HeldMicrophoneUnavailable is MicrophoneUnavailable


def test_a_listener_error_that_is_not_a_microphone_failure_is_not_masked() -> None:
    service = ListenerService()
    failure = ValueError("the audio source broke")
    source = FailingSource(failure)
    service.source = source

    with pytest.raises(ValueError) as raised:
        service._listen(None, once=True)

    assert raised.value is failure
    assert source.entered == 1 and source.exited == 1
    assert service.activation.stop_calls == 1
    assert service.warnings == []
    assert error_messages(service) == []
