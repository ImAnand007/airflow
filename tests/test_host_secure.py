from __future__ import annotations

import io
from collections.abc import Iterator
from types import SimpleNamespace

import pytest

from runtime import host, wire
from runtime.executor import Executor
from runtime.server import Server
from runtime.service import HIDDEN_TEXT, Service


class FakeGuards:
    def __init__(self, active: bool = False, error: Exception | None = None) -> None:
        self.active = active
        self.error = error
        self.calls = 0

    def secure_input_active(self) -> bool:
        self.calls += 1

        if self.error is not None:
            raise self.error

        return self.active


class FakeHost:
    def __init__(self, guards: FakeGuards) -> None:
        self.guards = guards


class UnavailableHost:
    @property
    def guards(self) -> FakeGuards:
        raise NotImplementedError("no host for this platform")


@pytest.fixture(autouse=True)
def clear_host() -> Iterator[None]:
    yield
    host.set_host(None)


def install(guards: FakeGuards) -> FakeGuards:
    host.set_host(FakeHost(guards))
    return guards


def make_server(service: Service) -> tuple[Server, io.StringIO]:
    writer = io.StringIO()
    server = Server(lambda **_: service, [], writer, settings=object())
    server._service = service
    return server, writer


@pytest.mark.parametrize("active", [True, False])
def test_executor_secure_input_comes_from_the_host(active: bool) -> None:
    guards = install(FakeGuards(active))

    assert Executor._secure() is active
    assert guards.calls == 1


def test_executor_treats_a_failed_host_probe_as_secure() -> None:
    install(FakeGuards(error=RuntimeError("the probe is unavailable")))

    assert Executor._secure() is True


def test_executor_treats_an_unavailable_host_as_secure() -> None:
    host.set_host(UnavailableHost())

    assert Executor._secure() is True


@pytest.mark.parametrize("active", [True, False])
def test_service_secure_input_comes_from_the_host(active: bool) -> None:
    guards = install(FakeGuards(active))
    service = Service(overlay=False)

    assert service._is_secure_input() is active
    assert guards.calls == 1


def test_service_treats_a_failed_host_probe_as_secure() -> None:
    install(FakeGuards(error=RuntimeError("the probe is unavailable")))
    service = Service(overlay=False)

    assert service._secure() is True


def test_service_hides_transcripts_when_the_host_reports_secure_input() -> None:
    install(FakeGuards(True))
    events: list[tuple[str, dict]] = []
    service = Service(overlay=False, on_event=lambda kind, data: events.append((kind, dict(data))))

    service._emit("transcript", {"text": "abrí notas", "lang": "es"})

    assert events == [("transcript", {"text": HIDDEN_TEXT, "lang": "es"})]


@pytest.mark.parametrize("active", [True, False])
def test_server_secure_input_comes_from_the_service_host_path(active: bool) -> None:
    guards = install(FakeGuards(active))
    server, _writer = make_server(Service(overlay=False))

    assert server._is_secure_input_active() is active
    assert guards.calls == 1


def test_server_hides_a_final_transcript_when_the_host_probe_fails() -> None:
    install(FakeGuards(error=RuntimeError("the probe is unavailable")))
    report = SimpleNamespace(transcript="abrí notas", lang="es")
    server, writer = make_server(Service(overlay=False))

    server._send_final_transcript(report, "abrí notas", "es")

    assert [wire.decode(line) for line in writer.getvalue().splitlines()] == [
        wire.Transcript(HIDDEN_TEXT, "es", True)]


@pytest.mark.parametrize("probe", [True, False])
def test_an_injected_secure_probe_still_takes_precedence_over_the_host(probe: bool) -> None:
    guards = install(FakeGuards(not probe))
    report = SimpleNamespace(transcript="abrí notas", lang="es")
    writer = io.StringIO()
    server = Server(lambda **_: Service(overlay=False), [], writer, settings=object(),
                    secure_input=lambda: probe)
    server._service = Service(overlay=False)

    server._send_final_transcript(report, "abrí notas", "es")

    expected = HIDDEN_TEXT if probe else "abrí notas"
    assert [wire.decode(line) for line in writer.getvalue().splitlines()] == [
        wire.Transcript(expected, "es", True)]
    assert guards.calls == 0
