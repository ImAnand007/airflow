from __future__ import annotations

import io
import threading
from collections.abc import Callable
from types import SimpleNamespace

import pytest

from runtime import server as server_module
from runtime import wire
from tests.support.server_fakes import FakePermissions, FakeService, FakeSettings, factory_for
from tests.support.server_streams import Recording


def make_server(
    service_factory: Callable[..., object],
    presence: Callable[[], tuple[bool, str | None]] | None = None,
) -> tuple[server_module.Server, Recording]:
    records = Recording()
    server = server_module.Server(
        service_factory,
        [],
        records,
        error_writer=io.StringIO(),
        settings=FakeSettings(wire.Settings()),
        permissions=FakePermissions({}),
        presence=presence if presence is not None else lambda: (False, None),
    )
    return server, records


def state_values(records: list[object]) -> list[str]:
    return [record.value for record in records if isinstance(record, wire.State)]


class GatedPresence:
    def __init__(self) -> None:
        self.entered = threading.Event()
        self.release = threading.Event()
        self._calls = 0

    def __call__(self) -> tuple[bool, str | None]:
        self._calls += 1
        if self._calls == 1:
            self.entered.set()
            assert self.release.wait(2.0)
        return False, None


def test_a_slow_presence_probe_cannot_emit_a_stale_state_after_stop() -> None:
    presence = GatedPresence()
    server, records = make_server(factory_for(FakeService()), presence)
    event_thread = threading.Thread(target=server._on_event, args=("state", {"value": "listening"}))
    event_thread.start()
    assert presence.entered.wait(2.0)

    stopped = threading.Event()

    def stop() -> None:
        server._stop()
        stopped.set()

    stop_thread = threading.Thread(target=stop)
    stop_thread.start()
    try:
        assert stopped.wait(2.0)
    finally:
        presence.release.set()
        stop_thread.join(2.0)
        event_thread.join(2.0)

    assert state_values(records.records()) == ["stopped"]


def test_a_slow_presence_probe_cannot_emit_a_stale_state_after_quit() -> None:
    presence = GatedPresence()
    server, records = make_server(factory_for(FakeService()), presence)
    event_thread = threading.Thread(target=server._on_event, args=("state", {"value": "listening"}))
    event_thread.start()
    assert presence.entered.wait(2.0)
    try:
        server._handle('{"v": 1, "type": "quit"}')
    finally:
        presence.release.set()
        event_thread.join(2.0)

    assert state_values(records.records()) == []
    assert any(isinstance(record, wire.Bye) for record in records.records())


def test_a_newer_state_supersedes_an_older_state_still_probing_presence() -> None:
    presence = GatedPresence()
    server, records = make_server(factory_for(FakeService()), presence)
    event_thread = threading.Thread(target=server._on_event, args=("state", {"value": "listening"}))
    event_thread.start()
    assert presence.entered.wait(2.0)
    try:
        server._on_event("state", {"value": "idle"})
    finally:
        presence.release.set()
        event_thread.join(2.0)

    assert state_values(records.records()) == ["idle"]


class StoppingServer(server_module.Server):
    def _resume_state_events(self, *args: object) -> bool:
        self._stop()
        return super()._resume_state_events(*args)


def test_a_typed_command_cannot_resume_state_events_after_stop() -> None:
    service = FakeService()
    records = Recording()
    server = StoppingServer(
        factory_for(service),
        [],
        records,
        error_writer=io.StringIO(),
        settings=FakeSettings(wire.Settings()),
        permissions=FakePermissions({}),
        presence=lambda: (False, None),
    )

    server._run_command("abrí notas", "en")
    service.emit("state", {"value": "listening"})

    assert state_values(records.records()) == ["stopped"]
    assert service.stop_flag.is_set()
    assert not service.live.started.is_set()


class BlockingFailingStartService(FakeService):
    def __init__(self) -> None:
        super().__init__()
        self.fail_start = False
        self.start_entered = threading.Event()
        self.release_start = threading.Event()

    def start(self) -> None:
        if not self.fail_start:
            super().start()
            return

        self.start_entered.set()
        assert self.release_start.wait(2.0)
        raise RuntimeError("the listener refused to start")


def test_a_failed_start_does_not_overwrite_a_concurrent_resume() -> None:
    service = BlockingFailingStartService()

    def on_finish(self: FakeService, text: str, lang: str) -> SimpleNamespace:
        self.emit("action", {"line": "open_app", "status": "done"})
        return SimpleNamespace(transcript=text, lang=lang)

    service.on_finish = on_finish
    server, records = make_server(factory_for(service))
    server._start()
    server._stop()
    service.fail_start = True
    raised: list[Exception] = []

    def start() -> None:
        try:
            server._start()
        except RuntimeError as error:
            raised.append(error)

    start_thread = threading.Thread(target=start)
    start_thread.start()
    assert service.start_entered.wait(2.0)
    try:
        server._run_command("abrí notas", "en")
    finally:
        service.release_start.set()
        start_thread.join(2.0)

    service.emit("state", {"value": "idle"})

    assert len(raised) == 1
    assert state_values(records.records()) == ["loading", "idle", "stopped", "listening", "idle"]


class EmittingFailingStartService(BlockingFailingStartService):
    def __init__(self) -> None:
        super().__init__()
        self.emit_on_failure = False

    def start(self) -> None:
        if self.emit_on_failure:
            self.emit("state", {"value": "listening"})
            raise RuntimeError("the listener refused to start")
        super().start()


def test_a_failed_start_restores_suppression_even_after_emitting_a_state() -> None:
    service = EmittingFailingStartService()
    server, records = make_server(factory_for(service))
    server._start()
    server._stop()
    service.emit_on_failure = True

    with pytest.raises(RuntimeError):
        server._start()
    service.emit("state", {"value": "idle"})

    assert state_values(records.records()) == ["loading", "idle", "stopped", "listening"]
