from __future__ import annotations

import io

from runtime import server as server_module
from runtime import wire
from runtime.command_owner import CommandOwner
from runtime.historyclear import HISTORY_BUSY_MESSAGE
from tests.support.server_fakes import FakeService, FakeSettings, factory_for


class OwnedHistoryLive:
    def __init__(self, entries: int = 3) -> None:
        self.command_owner = CommandOwner()
        self.entries = entries
        self.clear_calls = 0
        self.contender_acquired: list[bool] = []
        self.clear_error: Exception | None = None

    def clear_history(self) -> int:
        self.clear_calls += 1
        contender = object()
        acquired = self.command_owner.try_acquire(contender)
        self.contender_acquired.append(acquired)
        if acquired:
            self.command_owner.release(contender)
        if self.clear_error is not None:
            raise self.clear_error

        return self.entries


class HistoryService(FakeService):
    def __init__(self, entries: int = 3) -> None:
        super().__init__()
        self.live = OwnedHistoryLive(entries)


class ProbingWriter(io.StringIO):
    def __init__(self, owner: CommandOwner) -> None:
        super().__init__()
        self._owner = owner
        self.new_command_token = object()
        self.acquired_during_ack = False

    def write(self, text: str) -> int:
        if '"history_cleared"' in text:
            self.acquired_during_ack = self._owner.try_acquire(self.new_command_token)

        return super().write(text)


class FailingAckWriter(io.StringIO):
    def __init__(self) -> None:
        super().__init__()
        self.lines: list[str] = []
        self.has_failed = False

    def write(self, text: str) -> int:
        if not self.has_failed:
            self.has_failed = True
            raise RuntimeError("acknowledgment failed")

        self.lines.append(text)
        return len(text)


class ClosedWriter(io.StringIO):
    def write(self, text: str) -> int:
        raise BrokenPipeError()


def server_for(service: HistoryService, writer: io.StringIO | None = None) -> tuple[server_module.Server, io.StringIO]:
    records = writer if writer is not None else io.StringIO()
    server = server_module.Server(factory_for(service), [], records, settings=FakeSettings(wire.Settings()))
    server._ensure_service()
    return server, records


def decoded_lines(lines: list[str]) -> list[object]:
    return [wire.decode(line) for line in lines if line]


def decoded_records(writer: io.StringIO) -> list[object]:
    return [wire.decode(line) for line in writer.getvalue().splitlines() if line]


def assert_owner_is_free(owner: CommandOwner) -> None:
    token = object()
    assert owner.try_acquire(token)
    owner.release(token)


def test_an_idle_history_clear_holds_the_live_until_the_acknowledgment_is_sent() -> None:
    service = HistoryService(entries=4)
    live = service.live
    server, writer = server_for(service)

    server._handle(wire.encode(wire.HistoryClear()))

    assert live.clear_calls == 1
    assert live.contender_acquired == [False]
    assert decoded_records(writer) == [wire.HistoryCleared(4)]
    assert_owner_is_free(live.command_owner)


def test_a_new_command_cannot_acquire_the_live_before_the_history_clear_acknowledgment() -> None:
    service = HistoryService(entries=2)
    live = service.live
    writer = ProbingWriter(live.command_owner)
    server, _records = server_for(service, writer)

    try:
        server._handle(wire.encode(wire.HistoryClear()))

        assert live.contender_acquired == [False]
        assert writer.acquired_during_ack is False
        assert decoded_records(writer) == [wire.HistoryCleared(2)]
        assert_owner_is_free(live.command_owner)
    finally:
        live.command_owner.release(writer.new_command_token)


def test_history_clear_is_refused_while_another_command_owns_the_live() -> None:
    service = HistoryService(entries=7)
    live = service.live
    active_token = object()
    assert live.command_owner.try_acquire(active_token)
    server, writer = server_for(service)

    try:
        server._handle(wire.encode(wire.HistoryClear()))

        assert live.clear_calls == 0
        assert live.contender_acquired == []
        errors = decoded_records(writer)
        assert errors == [wire.Error(HISTORY_BUSY_MESSAGE, False)]
        assert errors[0].fatal is False
        assert "try again" in errors[0].message
        assert not live.command_owner.try_acquire(object())
    finally:
        live.command_owner.release(active_token)

    assert_owner_is_free(live.command_owner)


def test_history_clear_releases_the_live_when_clearing_raises() -> None:
    service = HistoryService(entries=5)
    live = service.live
    live.clear_error = RuntimeError("clearing failed")
    server, writer = server_for(service)

    server._handle(wire.encode(wire.HistoryClear()))

    assert live.clear_calls == 1
    assert live.contender_acquired == [False]
    assert decoded_records(writer) == [wire.Error("RuntimeError", False)]
    assert_owner_is_free(live.command_owner)


def test_history_clear_releases_the_live_when_sending_the_acknowledgment_raises() -> None:
    service = HistoryService(entries=6)
    live = service.live
    writer = FailingAckWriter()
    server, _records = server_for(service, writer)

    server._handle(wire.encode(wire.HistoryClear()))

    assert live.clear_calls == 1
    assert live.contender_acquired == [False]
    assert decoded_lines(writer.lines) == [wire.Error("RuntimeError", False)]
    assert_owner_is_free(live.command_owner)


def test_history_clear_releases_the_live_when_the_record_stream_is_closed() -> None:
    service = HistoryService(entries=8)
    live = service.live
    errors = io.StringIO()
    server = server_module.Server(factory_for(service), [], ClosedWriter(), error_writer=errors,
                                  settings=FakeSettings(wire.Settings()))
    server._ensure_service()

    server._handle(wire.encode(wire.HistoryClear()))

    assert live.clear_calls == 1
    assert live.contender_acquired == [False]
    assert errors.getvalue() == "the record stream is closed: BrokenPipeError\n"
    assert_owner_is_free(live.command_owner)
