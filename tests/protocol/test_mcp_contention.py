import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from types import SimpleNamespace

from runtime.actions import Action
from runtime.axtree import Snapshot
from runtime.live_types import LiveReport
from runtime.mcp.enums import TaskStatus
from runtime.mcp.facade import ActionResult, Facade, Observation, ServiceFacade
from runtime.mcp.tools import build_tools
from runtime.result import Result
from tests.protocol.test_mcp_harness import FakeFacade
from tests.support import axfakes as F


class RecordingFacade(FakeFacade):
    def __init__(self) -> None:
        super().__init__()
        self.events: list[str] = []

    @contextmanager
    def serialize(self) -> Iterator[None]:
        self.events.append("enter")
        try:
            yield
        finally:
            self.events.append("exit")

    def act(self, action: Action, language: str) -> ActionResult:
        self.events.append(f"act {action.line()}")
        return super().act(action, language)

    def observe(self, include_picture: bool) -> Observation:
        self.events.append(f"observe {include_picture}")
        return super().observe(include_picture)


class FakeStop:
    def __init__(self) -> None:
        self.flag = False

    def set(self) -> None:
        self.flag = True

    def clear(self) -> None:
        self.flag = False

    def is_set(self) -> bool:
        return self.flag


class BlockingExecutor:
    def __init__(self, on_line: Callable[[str], None] | None = None) -> None:
        self.stop = FakeStop()
        self.dry_run = False
        self.ran: list[tuple[str, str]] = []
        self.blocked = threading.Event()
        self.release = threading.Event()
        self.on_line = on_line

    def run(self, action: Action, snapshot: Snapshot, language: str, wait: bool = True) -> Result:
        line = action.line()
        self.ran.append((line, language))

        if self.on_line is not None:
            self.on_line(line)

        if line == "press #1":
            self.blocked.set()
            assert self.release.wait(3.0)

        return Result("done", line, detail="ok")


class RecordingReader(F.FakeReader):
    def __init__(self, ax: F.CountingAX, events: list[str]) -> None:
        super().__init__(ax)
        self.events = events
        self.phase = "read"

    def window(self, pid: int, limits: object) -> tuple[dict, dict]:
        self.events.append(f"{self.phase}-read")
        return super().window(pid, limits)


class FakeLive:
    def __init__(self, reader: RecordingReader, events: list[str],
                 on_line: Callable[[str], None] | None = None) -> None:
        self.ex = BlockingExecutor(on_line)
        self.session = SimpleNamespace(reader=reader)
        self.events = events
        self.started = threading.Event()
        self.started_count = 0
        self.finished: list[tuple[str, str]] = []

    def start(self) -> None:
        self.started_count += 1
        self.events.append("task-start")
        self.started.set()

    def speech_started(self) -> None:
        pass

    def finish(self, text: str, language: str) -> LiveReport:
        self.finished.append((text, language))
        return LiveReport(answer="ok")


class FakeService:
    def __init__(self, live: FakeLive) -> None:
        self.live = live
        self.dry_run = False
        self.default_lang = "en"

    def build(self) -> None:
        pass


def make_facade(events: list[str] | None = None) -> tuple[ServiceFacade, FakeLive, RecordingReader]:
    log = events if events is not None else []
    reader = RecordingReader(F.CountingAX(F.heavy_page()), log)
    live = FakeLive(reader, log, lambda line: _phase_after_line(reader, line))
    return ServiceFacade(FakeService(live), mode="act"), live, reader


def _phase_after_line(reader: RecordingReader, line: str) -> None:
    if line == "key enter":
        reader.phase = "after-batch"


def wait_for_status(facade: ServiceFacade, identifier: str) -> str:
    for _ in range(200):
        record = facade.task_status(identifier)
        if record is not None and record.status != TaskStatus.RUNNING:
            return record.status
        time.sleep(0.005)
    raise AssertionError("the task never finished")


def test_the_fake_facade_satisfies_the_facade_protocol() -> None:
    assert isinstance(FakeFacade(), Facade)


def test_the_act_tool_serializes_the_whole_batch_and_its_observation() -> None:
    facade = RecordingFacade()

    result = build_tools(facade).call({
        "name": "freefall_act",
        "arguments": {"lines": ["press #1", "key enter"], "observe_after": True},
    })

    assert result["isError"] is False
    assert facade.events == ["enter", "act press #1", "act key enter", "observe False", "exit"]


def test_the_act_tool_serializes_a_failed_batch_without_observing() -> None:
    facade = RecordingFacade()

    result = build_tools(facade).call({
        "name": "freefall_act",
        "arguments": {"lines": ["explode"], "observe_after": True, "include_picture": True},
    })

    assert result["isError"] is True
    assert facade.events == ["enter", "exit"]


def test_a_task_waits_while_the_facade_serialization_is_held_and_stop_does_not() -> None:
    facade, live, _ = make_facade()
    with facade.serialize():
        identifier = facade.run_task("open the notes", "en")
        assert not live.started.wait(0.05)

        facade.stop()

        assert live.ex.stop.is_set() is True

    assert wait_for_status(facade, identifier) == TaskStatus.STOPPED
    assert not live.started.is_set()
    assert live.finished == []


def test_a_whole_blocked_batch_and_its_observation_finish_before_a_task_starts() -> None:
    events: list[str] = []
    facade, live, _ = make_facade(events)
    facade.observe(False)
    events.clear()
    results: list[dict] = []

    def run_act() -> None:
        results.append(build_tools(facade).call({
            "name": "freefall_act",
            "arguments": {"lines": ["press #1", "key enter"], "observe_after": True},
        }))

    worker = threading.Thread(target=run_act)
    worker.start()
    assert live.ex.blocked.wait(2.0)

    identifier = facade.run_task("open the notes", "en")
    assert not live.started.wait(0.05)

    facade.stop()

    assert live.ex.stop.is_set() is True

    live.ex.release.set()
    worker.join(3.0)
    assert not worker.is_alive()
    assert results and results[0]["isError"] is False
    assert len(results[0]["content"]) == 2
    assert wait_for_status(facade, identifier) == TaskStatus.STOPPED
    assert not live.started.is_set()
    assert live.finished == []
    assert events == ["read-read", "read-read", "after-batch-read"]
