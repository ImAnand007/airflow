from __future__ import annotations

import io
import threading
from collections.abc import Callable
from types import SimpleNamespace

from runtime import server as server_module
from runtime import wire
from runtime.command_queue import CommandQueue
from tests.support.server_fakes import FakeService, FakeSettings, factory_for
from tests.support.server_harness import Harness, say


class BlockingService(FakeService):
    def __init__(self, *, block_on: str = "first") -> None:
        super().__init__()
        self.block_on = block_on
        self.seen: list[str] = []
        self.first_started = threading.Event()
        self.release = threading.Event()

    def on_finish(self, service: FakeService, text: str, lang: str) -> SimpleNamespace:
        self.seen.append(text)
        if text == self.block_on:
            self.first_started.set()
            self.release.wait(2.0)
        return SimpleNamespace(transcript=text, lang=lang)


class ConfirmingService(FakeService):
    def __init__(self) -> None:
        super().__init__()
        self.answers: list[bool] = []
        self.seen: list[str] = []

    def on_finish(self, service: FakeService, text: str, lang: str) -> SimpleNamespace:
        self.seen.append(text)
        if text == "ask":
            answer = self.confirmer.ask("¿Mando?", SimpleNamespace(kind="send"), lang)
            self.answers.append(answer)
        return SimpleNamespace(transcript=text, lang=lang)


class CancellingBuildService(FakeService):
    def __init__(self) -> None:
        super().__init__()
        self.on_build: Callable[[], None] = lambda: None

    def build(self) -> None:
        self.built = True
        self.on_build()


class RecordingFlag:
    def __init__(self) -> None:
        self.clears = 0

    def clear(self) -> None:
        self.clears += 1


def server_for(factory: Callable[..., object]) -> tuple[server_module.Server, io.StringIO]:
    writer = io.StringIO()
    server = server_module.Server(factory, [], writer, settings=FakeSettings(wire.Settings()))
    return server, writer


def test_cancel_discards_a_queued_command_and_keeps_the_stop_signal() -> None:
    service = BlockingService()
    with Harness(factory_for(service), detect_language=lambda _: "en") as harness:
        harness.pipe.feed(say("first"))
        assert service.first_started.wait(2.0)
        harness.pipe.feed(say("second"))
        harness.pipe.feed({"v": 1, "type": "cancel"})
        harness.pipe.feed({"v": 1, "type": "permissions_check"})
        harness.records.wait_for(lambda record: isinstance(record, wire.Permissions))

        assert harness.server._say_jobs.empty()
        assert service.stop_flag.is_set()

        service.release.set()
        harness.records.wait_for(lambda record: record == wire.Transcript("first", "en", True))
        assert service.stop_flag.is_set()

        harness.pipe.feed(say("third"))
        harness.records.wait_for(lambda record: record == wire.Transcript("third", "en", True))
        assert not service.stop_flag.is_set()

    assert service.seen == ["first", "third"]


def test_stop_cancels_a_pending_question_and_discards_queued_commands() -> None:
    service = ConfirmingService()
    with Harness(factory_for(service), detect_language=lambda _: "en", confirm_timeout=5.0) as harness:
        harness.pipe.feed(say("ask"))
        request = harness.records.wait_for(lambda record: isinstance(record, wire.ConfirmRequest))
        harness.pipe.feed(say("second"))
        harness.pipe.feed({"v": 1, "type": "stop"})
        closed = harness.records.wait_for(lambda record: isinstance(record, wire.ConfirmClosed))
        harness.records.wait_for(lambda record: record == wire.State("stopped"))

        assert closed.id == request.id and closed.reason == "cancelled"
        assert harness.server._say_jobs.empty()
        assert service.stop_flag.is_set()
        assert service.answers == [False]

    assert service.seen == ["ask"]


def test_cancel_closes_a_pending_confirmation() -> None:
    service = ConfirmingService()
    with Harness(factory_for(service), detect_language=lambda _: "en", confirm_timeout=5.0) as harness:
        harness.pipe.feed(say("ask"))
        request = harness.records.wait_for(lambda record: isinstance(record, wire.ConfirmRequest))
        harness.pipe.feed({"v": 1, "type": "cancel"})
        harness.pipe.feed({"v": 1, "type": "permissions_check"})
        closed = harness.records.wait_for(lambda record: isinstance(record, wire.ConfirmClosed))
        harness.records.wait_for(lambda record: isinstance(record, wire.Permissions))

        assert closed.id == request.id and closed.reason == "cancelled"
        assert service.stop_flag.is_set()

    assert service.answers == [False]


def test_quit_discards_a_queued_command_and_signals_stop() -> None:
    service = BlockingService()
    with Harness(factory_for(service), detect_language=lambda _: "en") as harness:
        harness.pipe.feed(say("first"))
        assert service.first_started.wait(2.0)
        harness.pipe.feed(say("second"))
        harness.pipe.feed({"v": 1, "type": "quit"})
        harness.records.wait_for(lambda record: isinstance(record, wire.Bye))

        assert harness.server._say_jobs.empty()
        assert service.stop_flag.is_set()

        service.release.set()

    assert service.seen == ["first"]


def test_client_leaving_cancels_a_pending_question_and_discards_queued_commands() -> None:
    service = ConfirmingService()
    with Harness(factory_for(service), detect_language=lambda _: "en", confirm_timeout=5.0) as harness:
        harness.pipe.feed(say("ask"))
        request = harness.records.wait_for(lambda record: isinstance(record, wire.ConfirmRequest))
        harness.pipe.feed(say("second"))
        harness.pipe.end()
        harness.thread.join(3)
        closed = harness.records.wait_for(lambda record: isinstance(record, wire.ConfirmClosed))

        assert not harness.thread.is_alive()
        assert closed.id == request.id and closed.reason == "cancelled"
        assert harness.server._say_jobs.empty()
        assert service.stop_flag.is_set()

    assert service.answers == [False] and service.seen == ["ask"]


def test_cancel_during_service_creation_stops_the_new_service_before_building() -> None:
    service = FakeService()
    holder: list[server_module.Server] = []

    def factory(**kwargs: object) -> FakeService:
        holder[0]._cancel()
        service.configure(**kwargs)
        return service

    server, writer = server_for(factory)
    holder.append(server)

    server._run_command("abrí notas", "en")

    assert service.built is False
    assert service.stop_flag.is_set()
    assert not service.live.started.is_set()
    assert writer.getvalue() == ""


def test_cancel_during_build_does_not_clear_the_stop_signal_or_start_the_command() -> None:
    service = CancellingBuildService()
    server, writer = server_for(lambda **kwargs: service)
    service.on_build = server._cancel
    server._service = service

    server._run_command("abrí notas", "en")

    assert service.built is True
    assert service.stop_flag.is_set()
    assert not service.live.started.is_set()
    assert writer.getvalue() == ""


def test_a_cancelled_generation_cannot_clear_the_stop_flag() -> None:
    queue = CommandQueue()
    old_generation = queue.generation()
    queue.put("contraseña", "es")
    new_generation = queue.cancel()
    flag = RecordingFlag()

    assert new_generation != old_generation
    assert queue.empty()
    assert queue.start_if_current(old_generation, flag) is False
    assert flag.clears == 0


def test_cancel_during_a_startup_action_marks_the_generation_stale() -> None:
    queue = CommandQueue()
    generation = queue.generation()
    queue.put("pending", "en")

    def cancel() -> None:
        queue.cancel()

    assert queue.run_when_current(generation, cancel) is False
    assert queue.empty()
