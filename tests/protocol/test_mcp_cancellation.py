import threading
import time
from collections.abc import Callable
from types import SimpleNamespace

import pytest

from runtime.live_types import LiveReport
from runtime.mcp.enums import TaskStatus
from runtime.mcp.facade import ServiceFacade
from runtime.mcp.tools import build_tools
from runtime.result import Result
from tests.support import axfakes as F


class PlainStop:
    def __init__(self) -> None:
        self.flag = False

    def set(self) -> None:
        self.flag = True

    def clear(self) -> None:
        self.flag = False

    def is_set(self) -> bool:
        return self.flag


class RevisionStop:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._flag = False
        self._revision = 0

    def revision(self) -> int:
        with self._lock:
            return self._revision

    def set(self) -> None:
        with self._lock:
            self._revision += 1
            self._flag = True

    def clear(self) -> None:
        with self._lock:
            self._flag = False

    def clear_if_current(self, revision: int) -> bool:
        with self._lock:
            if self._revision != revision:
                return False

            self._flag = False
            return True

    def is_set(self) -> bool:
        with self._lock:
            return self._flag


class BlockingExecutor:
    def __init__(self, stop: object) -> None:
        self.stop = stop
        self.dry_run = False
        self.ran: list[str] = []
        self.blocked = threading.Event()
        self.release = threading.Event()

    def run(self, action, snapshot, language: str, wait: bool = True) -> Result:
        line = action.line()
        self.ran.append(line)
        if line == "press #1":
            self.blocked.set()
            assert self.release.wait(3.0)

        return Result("done", line, detail="ok")


class FakeLive:
    def __init__(self, stop: object, reader: object | None = None) -> None:
        self.ex = BlockingExecutor(stop)
        self.session = SimpleNamespace(reader=reader)
        self.answer = "the note is open"
        self.started_count = 0
        self.start_entered = threading.Event()
        self.start_release: threading.Event | None = None
        self.speech_started_count = 0
        self.finished: list[tuple[str, str]] = []
        self.last_site: str | None = None

    def start(self) -> None:
        self.started_count += 1
        self.start_entered.set()
        if self.start_release is not None:
            assert self.start_release.wait(3.0)

    def speech_started(self) -> None:
        self.speech_started_count += 1

    def finish(self, text: str, language: str) -> object:
        self.finished.append((text, language))
        return LiveReport(answer=self.answer)


class FakeService:
    def __init__(self, live: FakeLive | None, built_live: FakeLive | None = None) -> None:
        self.live = live
        self.built_live = built_live if built_live is not None else live
        self.dry_run = False
        self.default_lang = "en"

    def build(self) -> None:
        self.live = self.built_live


def make_facade(stop: object) -> tuple[ServiceFacade, FakeLive]:
    reader = F.FakeReader(F.CountingAX(F.heavy_page()))
    live = FakeLive(stop, reader)
    return ServiceFacade(FakeService(live), mode="act"), live


def wait_for_status(facade: ServiceFacade, identifier: str) -> str:
    for _ in range(200):
        record = facade.task_status(identifier)
        if record is not None and record.status != TaskStatus.RUNNING:
            return record.status
        time.sleep(0.005)
    raise AssertionError("the task never finished")


@pytest.mark.parametrize("stop_factory", [PlainStop, RevisionStop])
def test_a_task_stopped_while_queued_behind_a_batch_never_starts(stop_factory: Callable[[], object]) -> None:
    stop = stop_factory()
    facade, live = make_facade(stop)
    facade.observe(False)
    outcomes: list[dict] = []

    def run_batch() -> None:
        outcomes.append(build_tools(facade).call({
            "name": "freefall_act",
            "arguments": {"lines": ["press #1"]},
        }))

    worker = threading.Thread(target=run_batch)
    worker.start()
    assert live.ex.blocked.wait(2.0)

    identifier = facade.run_task("open the notes", "en")
    facade.stop()

    live.ex.release.set()
    worker.join(3.0)
    assert not worker.is_alive()
    assert outcomes and outcomes[0]["isError"] is False
    assert wait_for_status(facade, identifier) == TaskStatus.STOPPED
    assert live.started_count == 0
    assert live.finished == []
    assert stop.is_set() is True


@pytest.mark.parametrize("stop_factory", [PlainStop, RevisionStop])
def test_a_task_scheduled_before_the_live_service_exists_is_stopped(stop_factory: Callable[[], object]) -> None:
    stop = stop_factory()
    built_live = FakeLive(stop)
    service = FakeService(None, built_live)
    facade = ServiceFacade(service, mode="act")

    with facade.serialize():
        identifier = facade.run_task("open the notes", "en")
        facade.stop()

    assert wait_for_status(facade, identifier) == TaskStatus.STOPPED
    assert service.live is built_live
    assert built_live.started_count == 0
    assert built_live.finished == []
    assert stop.is_set() is True


def test_a_double_escape_during_the_wait_is_not_erased_by_the_queued_task() -> None:
    stop = RevisionStop()
    facade, live = make_facade(stop)

    with facade.serialize():
        identifier = facade.run_task("open the notes", "en")
        stop.set()
        stop.set()

    assert wait_for_status(facade, identifier) == TaskStatus.STOPPED
    assert stop.revision() == 2
    assert stop.is_set() is True
    assert live.started_count == 0
    assert live.finished == []


def test_a_stop_during_live_start_prevents_the_command_from_finishing() -> None:
    stop = RevisionStop()
    facade, live = make_facade(stop)
    live.start_release = threading.Event()

    identifier = facade.run_task("open the notes", "en")
    assert live.start_entered.wait(2.0)
    facade.stop()
    live.start_release.set()

    assert wait_for_status(facade, identifier) == TaskStatus.STOPPED
    assert live.started_count == 1
    assert live.speech_started_count == 0
    assert live.finished == []
    assert stop.is_set() is True


def test_a_judge_stopped_during_live_start_returns_without_finishing() -> None:
    stop = RevisionStop()
    facade, live = make_facade(stop)
    live.start_release = threading.Event()

    def stop_while_starting() -> None:
        assert live.start_entered.wait(2.0)
        facade.stop()
        live.start_release.set()

    helper = threading.Thread(target=stop_while_starting)
    helper.start()
    answer = facade.judge("is the dialog open", "en")
    helper.join(3.0)

    assert answer == ""
    assert live.started_count == 1
    assert live.finished == []
    assert stop.is_set() is True


@pytest.mark.parametrize("stop_factory", [PlainStop, RevisionStop])
def test_a_task_scheduled_after_a_stop_clears_the_old_stop(stop_factory: Callable[[], object]) -> None:
    stop = stop_factory()
    facade, live = make_facade(stop)
    facade.stop()

    identifier = facade.run_task("open the notes", "en")

    assert wait_for_status(facade, identifier) == TaskStatus.DONE
    assert live.started_count == 1
    assert live.finished == [("open the notes", "en")]
    assert stop.is_set() is False
