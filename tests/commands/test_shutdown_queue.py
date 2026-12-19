from __future__ import annotations

import sys
import threading
import time
from types import SimpleNamespace

from runtime import server as server_module
from runtime.command_queue import CommandQueue
from tests.support.server_fakes import FakeService, factory_for
from tests.support.server_harness import Harness, say


class RecordingFlag:
    def __init__(self) -> None:
        self.clears = 0

    def clear(self) -> None:
        self.clears += 1


class BlockingCloseService(FakeService):
    def __init__(self) -> None:
        super().__init__()
        self.started = threading.Event()
        self.release = threading.Event()
        self.closed = threading.Event()
        self.close_saw_live_worker: bool | None = None
        self.server: server_module.Server | None = None

    def on_finish(self, service: FakeService, text: str, lang: str) -> SimpleNamespace:
        self.started.set()
        assert self.release.wait(2.0)
        return SimpleNamespace(transcript=text, lang=lang)

    def close(self) -> None:
        self.close_saw_live_worker = self.server is not None and self.server._worker.is_alive()
        super().close()
        self.closed.set()


class BlockingFactoryService(FakeService):
    def __init__(self) -> None:
        super().__init__()
        self.closes = 0
        self.closed = threading.Event()

    def close(self) -> None:
        self.closes += 1
        super().close()
        self.closed.set()


class BlockingBuildService(FakeService):
    def __init__(self) -> None:
        super().__init__()
        self.build_started = threading.Event()
        self.release_build = threading.Event()
        self.build_finished = False
        self.closed = threading.Event()
        self.close_saw_finished_build: bool | None = None

    def build(self) -> None:
        self.build_started.set()
        assert self.release_build.wait(2.0)
        super().build()
        self.build_finished = True

    def close(self) -> None:
        self.close_saw_finished_build = self.build_finished
        super().close()
        self.closed.set()


def wait_until_closed(queue: CommandQueue) -> None:
    deadline = time.monotonic() + 2.0
    while not queue.is_closed() and time.monotonic() < deadline:
        time.sleep(0.005)
    assert queue.is_closed()


def test_closing_the_queue_invalidates_generations_and_blocks_actions() -> None:
    queue = CommandQueue()
    generation = queue.generation()
    flag = RecordingFlag()
    actions: list[str] = []
    queue.put("secret", "en")

    queue.close()

    assert queue.empty()
    assert queue.take() is None
    assert not queue.is_current(generation)
    assert not queue.is_current(queue.generation())
    assert not queue.run_when_current(generation, lambda: actions.append("run"))
    assert not queue.start_if_current(generation, flag)
    assert actions == [] and flag.clears == 0

    queue.put("after", "en")

    assert queue.empty()


def test_worker_clears_the_previous_command_while_waiting_for_the_next() -> None:
    queue = CommandQueue()
    finished = threading.Event()
    frames: list[object] = []

    def execute(text: str, lang: str, generation: int) -> None:
        frames.append(sys._getframe(1))
        finished.set()

    worker = threading.Thread(target=queue.work, args=(execute, lambda error: None), daemon=True)
    worker.start()
    queue.put("una contraseña", "es")
    assert finished.wait(2.0)

    deadline = time.monotonic() + 1.0
    while frames[0].f_locals.get("command") is not None and time.monotonic() < deadline:
        time.sleep(0.005)

    assert frames[0].f_locals.get("command") is None

    queue.close()
    worker.join(2.0)

    assert not worker.is_alive()


def test_shutdown_stops_the_worker_before_closing_the_service() -> None:
    service = BlockingCloseService()
    with Harness(factory_for(service), detect_language=lambda _: "en") as harness:
        service.server = harness.server
        harness.pipe.feed(say("first"))
        assert service.started.wait(2.0)
        harness.pipe.end()
        wait_until_closed(harness.server._say_jobs)
        service.release.set()
        assert service.closed.wait(2.0)
        harness.thread.join(3.0)

    assert service.close_saw_live_worker is False


def test_a_blocked_factory_returning_after_shutdown_closes_without_publishing_the_service() -> None:
    service = BlockingFactoryService()
    creation_started = threading.Event()
    release_creation = threading.Event()

    def factory(**kwargs: object) -> BlockingFactoryService:
        creation_started.set()
        assert release_creation.wait(2.0)
        service.configure(**kwargs)
        return service

    with Harness(factory, detect_language=lambda _: "en") as harness:
        harness.pipe.feed(say("first"))
        assert creation_started.wait(2.0)
        harness.pipe.end()
        wait_until_closed(harness.server._say_jobs)
        release_creation.set()
        assert service.closed.wait(2.0)
        harness.thread.join(3.0)

    assert service.closes == 1
    assert harness.server._service is None
    assert service.stop_flag.is_set()
    assert service.built is False
    assert not service.live.started.is_set()


def test_a_blocked_build_returning_after_shutdown_does_not_start_the_command() -> None:
    service = BlockingBuildService()
    with Harness(factory_for(service), detect_language=lambda _: "en") as harness:
        harness.pipe.feed(say("first"))
        assert service.build_started.wait(2.0)
        harness.pipe.end()
        wait_until_closed(harness.server._say_jobs)
        service.release_build.set()
        assert service.closed.wait(2.0)
        harness.thread.join(3.0)

    assert service.close_saw_finished_build is True
    assert service.built is True
    assert service.stop_flag.is_set()
    assert not service.live.started.is_set()
