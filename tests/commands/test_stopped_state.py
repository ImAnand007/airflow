from __future__ import annotations

import io
import threading
from types import SimpleNamespace

from runtime import server as server_module
from runtime import wire
from tests.support.server_fakes import FakePermissions, FakeService, FakeSettings, factory_for
from tests.support.server_harness import Harness, say


class SwitchableService(FakeService):
    def __init__(self) -> None:
        super().__init__()
        self.fails = False
        self.starts = 0
        self.started_twice = threading.Event()

    def start(self) -> None:
        if self.fails:
            raise RuntimeError("the listener refused to start")
        super().start()
        self.starts += 1
        if self.starts == 2:
            self.started_twice.set()


class EmittingWriter(io.StringIO):
    def __init__(self, service: FakeService) -> None:
        super().__init__()
        self.service = service

    def write(self, text: str) -> int:
        written = super().write(text)
        if wire.decode(text) == wire.State("stopped"):
            self.service.emit("state", {"value": "idle"})
        return written


def state_values(records: list[object]) -> list[str]:
    return [record.value for record in records if isinstance(record, wire.State)]


def test_a_stale_state_after_stop_does_not_replace_stopped() -> None:
    service = FakeService()
    with Harness(factory_for(service)) as harness:
        harness.pipe.feed({"v": 1, "type": "start"})
        harness.records.wait_for(lambda record: record == wire.State("idle"))
        harness.pipe.feed({"v": 1, "type": "stop"})
        harness.records.wait_for(lambda record: record == wire.State("stopped"))

        service.emit("state", {"value": "listening"})
        service.emit("state", {"value": "idle"})

        assert state_values(harness.records.records()) == ["loading", "idle", "stopped"]


def test_a_state_after_quit_is_not_sent_after_bye() -> None:
    service = FakeService()
    with Harness(factory_for(service)) as harness:
        harness.pipe.feed({"v": 1, "type": "start"})
        harness.records.wait_for(lambda record: record == wire.State("idle"))
        harness.pipe.feed({"v": 1, "type": "quit"})
        harness.records.wait_for(lambda record: isinstance(record, wire.Bye))

        service.emit("state", {"value": "listening"})

        assert state_values(harness.records.records()) == ["loading", "idle"]


def test_a_successful_start_after_stop_lets_state_events_through_again() -> None:
    service = SwitchableService()
    with Harness(factory_for(service)) as harness:
        harness.pipe.feed({"v": 1, "type": "start"})
        harness.records.wait_for(lambda record: record == wire.State("idle"))
        harness.pipe.feed({"v": 1, "type": "stop"})
        harness.records.wait_for(lambda record: record == wire.State("stopped"))

        harness.pipe.feed({"v": 1, "type": "start"})
        assert service.started_twice.wait(2.0)

        assert state_values(harness.records.records()) == ["loading", "idle", "stopped", "idle"]


def test_a_failed_start_after_stop_keeps_state_events_suppressed() -> None:
    service = SwitchableService()
    with Harness(factory_for(service)) as harness:
        harness.pipe.feed({"v": 1, "type": "start"})
        harness.records.wait_for(lambda record: record == wire.State("idle"))
        harness.pipe.feed({"v": 1, "type": "stop"})
        harness.records.wait_for(lambda record: record == wire.State("stopped"))

        service.fails = True
        harness.pipe.feed({"v": 1, "type": "start"})
        harness.records.wait_for(lambda record: isinstance(record, wire.Error))
        service.emit("state", {"value": "listening"})

        assert state_values(harness.records.records()) == ["loading", "idle", "stopped"]


def test_a_typed_command_after_stop_still_runs_and_shows_its_states() -> None:
    service = FakeService()

    def on_finish(self: FakeService, text: str, lang: str) -> SimpleNamespace:
        self.emit("action", {"line": "open_app", "status": "done"})
        return SimpleNamespace(transcript=text, lang=lang)

    service.on_finish = on_finish
    with Harness(factory_for(service), detect_language=lambda _: "es") as harness:
        harness.pipe.feed({"v": 1, "type": "start"})
        harness.records.wait_for(lambda record: record == wire.State("idle"))
        harness.pipe.feed({"v": 1, "type": "stop"})
        harness.records.wait_for(lambda record: record == wire.State("stopped"))

        harness.pipe.feed(say("abrí la calculadora"))
        transcript = harness.records.wait_for(lambda record: isinstance(record, wire.Transcript) and record.final)

        assert transcript.text == "abrí la calculadora"
        assert state_values(harness.records.records()) == ["loading", "idle", "stopped", "listening"]


def test_an_error_after_stop_is_still_reported() -> None:
    service = FakeService()
    with Harness(factory_for(service)) as harness:
        harness.pipe.feed({"v": 1, "type": "start"})
        harness.records.wait_for(lambda record: record == wire.State("idle"))
        harness.pipe.feed({"v": 1, "type": "stop"})
        harness.records.wait_for(lambda record: record == wire.State("stopped"))

        service.emit("error", {"message": "the microphone was lost"})
        error = harness.records.wait_for(lambda record: isinstance(record, wire.Error))

        assert error.message == "the microphone was lost"
        assert state_values(harness.records.records()) == ["loading", "idle", "stopped"]


def test_a_state_emitted_while_stopped_is_written_does_not_deadlock_or_follow_stopped() -> None:
    service = FakeService()
    writer = EmittingWriter(service)
    server = server_module.Server(factory_for(service), [], writer, error_writer=io.StringIO(),
                                  settings=FakeSettings(wire.Settings()), permissions=FakePermissions({}))
    finished = threading.Thread(target=lambda: (server._start(), server._stop()), daemon=True)

    finished.start()
    finished.join(2.0)

    assert not finished.is_alive()
    records = [wire.decode(line) for line in writer.getvalue().splitlines() if line]
    assert state_values(records) == ["loading", "idle", "stopped"]
