from __future__ import annotations

import pytest

from runtime.audio import MicrophoneUnavailable
from runtime.host import gemini_socket
from runtime.host.failure import AUTH_FAILURE, SocketFailure
from runtime.realtime.build import (
    NO_DEVICE_MESSAGE,
    NO_KEY_MESSAGE,
    NO_MICROPHONE_MESSAGE,
    NOT_OPENED_MESSAGE,
    build_session,
)
from runtime.realtime.codes import (
    LIVE_AUTH,
    LIVE_CONNECTION,
    LIVE_DEVICE,
    LIVE_KEY,
    LIVE_PERMISSION,
    LIVE_QUOTA,
    LIVE_SETUP,
    LIVE_TIMEOUT,
)
from runtime.realtime.gemini import GeminiLive
from runtime.realtime.openai import OpenAIRealtime
from runtime.realtime.opening import BackendFactory, BuildRequest
from runtime.realtime.schema import RealtimeError
from tests.host.test_socket_failure import (
    FakeError,
    FakeFoundation,
    FakeResponse,
    FakeTask,
)
from tests.realtime.test_build_key import FakeHost, FakeService

MODEL = "gemini-live-1"
KEY = "test-api-key"


class FakeAudio:
    def mic(self) -> object:
        raise MicrophoneUnavailable("no device")


class FakeBackend:
    def __init__(self, failure: RealtimeError | None = None) -> None:
        self.failure = failure
        self.closed = False

    def open(self, setup: object) -> None:
        if self.failure is not None:
            raise self.failure

    def close(self) -> None:
        self.closed = True


def _gemini_factory(task: FakeTask) -> BackendFactory:
    def make_backend(setting: str, key: str) -> GeminiLive:
        return GeminiLive(
            open_socket=lambda api_key: gemini_socket._open_with_foundation(
                FakeFoundation(task), api_key),
            api_key=key,
            model=MODEL,
        )

    return make_backend


class TimeoutSocket:
    def send(self, text: str, timeout: float) -> None:
        raise TimeoutError("websocket send timed out")

    def close(self) -> None:
        return None


class RejectedSocket:
    def send(self, text: str, timeout: float) -> None:
        raise SocketFailure("websocket send failed", AUTH_FAILURE, 401)

    def close(self) -> None:
        return None


def _open_over_fake_status(status: int | None, error: object = None) -> list[str]:
    task = FakeTask()
    if status is not None:
        task.response_object = FakeResponse(status)
    task.send_failure = error if error is not None else RuntimeError(
        f"{KEY} https://generativelanguage.googleapis.com provider detail")
    host = FakeHost(key=KEY)
    service = FakeService()
    runner = build_session(BuildRequest("gemini", host, service, _gemini_factory(task)))

    assert runner is None
    return service.warnings


def test_the_build_codes_are_the_exact_wire_values() -> None:
    assert NO_KEY_MESSAGE == "live.key"
    assert NO_MICROPHONE_MESSAGE == "live.permission"
    assert NO_DEVICE_MESSAGE == "live.device"
    assert NOT_OPENED_MESSAGE == "live.connection"
    assert (LIVE_KEY, LIVE_PERMISSION, LIVE_DEVICE, LIVE_CONNECTION) == (
        "live.key", "live.permission", "live.device", "live.connection")
    assert (LIVE_TIMEOUT, LIVE_AUTH, LIVE_QUOTA, LIVE_SETUP) == (
        "live.timeout", "live.auth", "live.quota", "live.setup")


def test_a_missing_key_reports_live_key() -> None:
    service = FakeService()

    assert build_session(BuildRequest("gemini", FakeHost(), service)) is None
    assert service.warnings == ["live.key"]


def test_a_denied_microphone_reports_live_permission() -> None:
    service = FakeService()
    host = FakeHost(key=KEY, permissions={"microphone": False})

    assert build_session(BuildRequest("gemini", host, service)) is None
    assert service.warnings == ["live.permission"]


def test_a_microphone_device_failure_reports_live_device() -> None:
    service = FakeService()
    host = FakeHost(key=KEY)
    host.audio = FakeAudio()
    backend = FakeBackend()

    runner = build_session(
        BuildRequest("gemini", host, service, lambda setting, key: backend))

    assert runner is None
    assert service.warnings == ["live.device"]
    assert backend.closed is True


def test_a_blank_key_rejected_by_the_socket_reports_live_key() -> None:
    service = FakeService()
    host = FakeHost(key=" ")

    runner = build_session(
        BuildRequest("gemini", host, service, _gemini_factory(FakeTask())))

    assert runner is None
    assert service.warnings == ["live.key"]


@pytest.mark.parametrize("status, expected", [
    (401, "live.auth"),
    (402, "live.quota"),
    (403, "live.auth"),
    (408, "live.timeout"),
    (429, "live.quota"),
    (400, "live.setup"),
    (404, "live.setup"),
    (500, "live.connection"),
    (503, "live.connection"),
])
def test_opening_keeps_the_native_http_failure_category_through_to_build(
        status: int, expected: str) -> None:
    warnings = _open_over_fake_status(status)

    assert warnings == [expected]
    assert KEY not in warnings[0]
    assert "provider detail" not in warnings[0]


def test_opening_a_native_timeout_reports_live_timeout() -> None:
    warnings = _open_over_fake_status(None, FakeError(-1001))

    assert warnings == ["live.timeout"]


def test_opening_a_native_authentication_error_reports_live_auth() -> None:
    warnings = _open_over_fake_status(None, FakeError(-1013))

    assert warnings == ["live.auth"]


def test_opening_a_generic_network_error_reports_live_connection() -> None:
    warnings = _open_over_fake_status(None, RuntimeError(f"{KEY} network down"))

    assert warnings == ["live.connection"]


def test_opening_a_local_timeout_reports_live_timeout() -> None:
    service = FakeService()
    backend = GeminiLive(lambda api_key: TimeoutSocket(), KEY, MODEL)
    runner = build_session(
        BuildRequest("gemini", FakeHost(key=KEY), service,
                     lambda setting, key: backend))

    assert runner is None
    assert service.warnings == ["live.timeout"]


def test_a_setup_rejection_keeps_its_code_and_never_exposes_provider_text() -> None:
    failure = RealtimeError(f"{KEY} provider said no", LIVE_SETUP)
    service = FakeService()

    runner = build_session(
        BuildRequest("gemini", FakeHost(key=KEY), service,
                     lambda setting, key: FakeBackend(failure)))

    assert runner is None
    assert service.warnings == ["live.setup"]
    assert KEY not in service.warnings[0]
    assert "provider said no" not in service.warnings[0]


def test_opening_openai_keeps_the_typed_auth_failure_through_to_build() -> None:
    service = FakeService()
    backend = OpenAIRealtime(
        lambda url, headers: RejectedSocket(), KEY, "gpt-realtime")
    runner = build_session(
        BuildRequest("openai", FakeHost(key=KEY), service,
                     lambda setting, key: backend))

    assert runner is None
    assert service.warnings == ["live.auth"]
    assert KEY not in service.warnings[0]


def test_an_unknown_realtime_code_falls_back_to_live_connection() -> None:
    failure = RealtimeError("raw provider text", "provider.internal")
    service = FakeService()

    runner = build_session(
        BuildRequest("gemini", FakeHost(key=KEY), service,
                     lambda setting, key: FakeBackend(failure)))

    assert runner is None
    assert service.warnings == ["live.connection"]
