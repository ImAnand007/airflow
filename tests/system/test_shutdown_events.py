from __future__ import annotations

import io
import threading
from collections.abc import Callable

from runtime import server as server_module
from runtime import wire
from tests.support.server_fakes import FakePermissions, FakeService, FakeSettings, factory_for
from tests.support.server_harness import Harness
from tests.support.server_streams import Pipe, Recording


START_RECORD = {"v": 1, "type": "start"}
QUIT_RECORD = '{"v": 1, "type": "quit"}'


def state_values(records: list[object]) -> list[str]:
    return [record.value for record in records if isinstance(record, wire.State)]


def make_server(
    writer: Recording,
    presence: Callable[[], tuple[bool, str | None]] | None = None,
) -> server_module.Server:
    return server_module.Server(
        factory_for(FakeService()),
        [],
        writer,
        error_writer=io.StringIO(),
        settings=FakeSettings(wire.Settings()),
        permissions=FakePermissions({}),
        presence=presence if presence is not None else lambda: (False, None),
    )


class EmittingCloseService(FakeService):
    def close(self) -> None:
        super().close()
        self.emit("state", {"value": "listening"})


class GatedPresence:
    def __init__(self) -> None:
        self.is_gated = False
        self.entered = threading.Event()
        self.release = threading.Event()

    def __call__(self) -> tuple[bool, str | None]:
        if self.is_gated:
            self.entered.set()
            assert self.release.wait(2.0)
        return False, None


class ByeGateWriter(Recording):
    def __init__(self) -> None:
        super().__init__()
        self.bye_started = threading.Event()
        self.release_bye = threading.Event()

    def write(self, text: str) -> int:
        if wire.decode(text) == wire.Bye():
            self.bye_started.set()
            assert self.release_bye.wait(2.0)
        return super().write(text)


class TranscriptGateWriter(Recording):
    def __init__(self) -> None:
        super().__init__()
        self.write_started = threading.Event()
        self.release_write = threading.Event()

    def write(self, text: str) -> int:
        if isinstance(wire.decode(text), wire.Transcript):
            self.write_started.set()
            assert self.release_write.wait(2.0)
        return super().write(text)


def test_shutdown_drops_a_service_state_emitted_while_closing() -> None:
    service = EmittingCloseService()
    with Harness(factory_for(service), presence=lambda: (False, None)) as harness:
        harness.pipe.feed(START_RECORD)
        harness.records.wait_for(lambda record: record == wire.State("idle"))
        harness.pipe.end()
        harness.thread.join(2.0)
        assert not harness.thread.is_alive()

    assert state_values(harness.records.records()) == ["loading", "idle"]


def test_shutdown_suppresses_a_state_callback_still_probing_presence() -> None:
    presence = GatedPresence()
    service = FakeService()
    with Harness(factory_for(service), presence=presence) as harness:
        harness.pipe.feed(START_RECORD)
        harness.records.wait_for(lambda record: record == wire.State("idle"))
        presence.is_gated = True
        state_thread = threading.Thread(
            target=harness.server._on_event,
            args=("state", {"value": "listening"}),
            daemon=True,
        )
        state_thread.start()
        try:
            assert presence.entered.wait(2.0)
            harness.pipe.end()
            harness.thread.join(2.0)
            assert not harness.thread.is_alive()
        finally:
            presence.release.set()
            state_thread.join(2.0)

    assert state_values(harness.records.records()) == ["loading", "idle"]


def test_a_record_sent_while_bye_is_written_is_not_written_after_bye() -> None:
    writer = ByeGateWriter()
    server = make_server(writer)
    results: list[bool] = []

    def send_late() -> None:
        results.append(server._send(wire.Transcript("late", "en", True)))

    terminating = threading.Thread(target=server._handle, args=(QUIT_RECORD,), daemon=True)
    late = threading.Thread(target=send_late, daemon=True)
    terminating.start()
    try:
        assert writer.bye_started.wait(2.0)
        late.start()
    finally:
        writer.release_bye.set()
        terminating.join(2.0)
        if late.ident is not None:
            late.join(2.0)

    records = writer.records()
    assert results == [False]
    assert not any(isinstance(record, wire.Transcript) for record in records)
    assert isinstance(records[-1], wire.Bye)


def test_shutdown_finishes_while_a_writer_holds_the_send_lock() -> None:
    service = FakeService()
    pipe = Pipe()
    writer = TranscriptGateWriter()
    server = server_module.Server(
        factory_for(service),
        pipe,
        writer,
        error_writer=io.StringIO(),
        settings=FakeSettings(wire.Settings()),
        permissions=FakePermissions({}),
        presence=lambda: (False, None),
    )
    serving = threading.Thread(target=server.serve, daemon=True)
    sending = threading.Thread(
        target=lambda: server._send(wire.Transcript("blocked", "en", True)),
        daemon=True,
    )
    serving.start()
    pipe.feed(START_RECORD)
    writer.wait_for(lambda record: record == wire.State("idle"))
    sending.start()
    try:
        assert writer.write_started.wait(2.0)
        pipe.end()
        serving.join(2.0)
        assert not serving.is_alive()
        assert service.running is False
    finally:
        writer.release_write.set()
        sending.join(2.0)
