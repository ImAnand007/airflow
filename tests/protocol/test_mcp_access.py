from __future__ import annotations

import io
import threading

import pytest

from runtime.mcp.enums import TaskStatus
from runtime.mcp.facade import ServiceFacade
from runtime.mcp.server import Server
from runtime.mcp.tasks import TaskRecord
from runtime.mcp.tools import build_tools
from runtime.recall import access
from tests.protocol.test_mcp_facade import FakeLive, FakeService, wait_for_status
from tests.protocol.test_mcp_harness import FakeFacade, Streams


class RecordingFacade(FakeFacade):
    def __init__(self) -> None:
        super().__init__()
        self.trusted_flags: list[bool] = []

    def run_task(self, text: str, language: str, arrival: int | None = None) -> str:
        self.trusted_flags.append(access.trusted())
        return super().run_task(text, language, arrival)

    def judge(self, question: str, language: str, arrival: int | None = None) -> str:
        self.trusted_flags.append(access.trusted())
        return super().judge(question, language, arrival)


class RecordingLive(FakeLive):
    def __init__(self) -> None:
        super().__init__()
        self.trusted_flags: list[bool] = []

    def finish(self, text: str, language: str) -> object:
        self.trusted_flags.append(access.trusted())
        return super().finish(text, language)


class FailingLive(FakeLive):
    def finish(self, text: str, language: str) -> object:
        raise RuntimeError("boom")


def test_queued_mcp_requests_run_untrusted_on_the_worker_thread() -> None:
    facade = RecordingFacade()
    facade.block_tasks = True
    streams = Streams()
    server = Server(build_tools(facade), streams, streams, error_writer=io.StringIO())
    thread = threading.Thread(target=server.serve, daemon=True)
    thread.start()

    try:
        streams.feed({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                      "params": {"name": "freefall_run_task", "arguments": {"text": "open the notes"}}})
        assert facade.running.wait(2.0)
        streams.feed({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                      "params": {"name": "freefall_judge", "arguments": {"question": "is it open"}}})
        assert not streams.messages()
        facade.release.set()
        streams.wait_for(lambda message: message.get("id") == 1)
        streams.wait_for(lambda message: message.get("id") == 2)
    finally:
        streams.end()
        thread.join(3.0)
        assert not thread.is_alive()

    assert facade.trusted_flags == [False, False]
    assert access.trusted() is True


def test_the_mcp_facade_runs_task_judge_and_thread_work_untrusted() -> None:
    live = RecordingLive()
    facade = ServiceFacade(FakeService(live))

    identifier = facade.run_task("open the notes", "en")
    assert wait_for_status(facade, identifier) == TaskStatus.DONE
    assert facade.judge("is it open", "en") == "the note is open"
    assert live.trusted_flags == [False, False]
    assert access.trusted() is True


def test_mcp_judge_resets_untrusted_after_an_exception() -> None:
    facade = ServiceFacade(FakeService(FailingLive()))

    with pytest.raises(RuntimeError):
        facade.judge("is it open", "en")

    assert access.trusted() is True


def test_a_mcp_task_that_fails_still_runs_untrusted() -> None:
    live = RecordingLive()
    live.finish = lambda text, language: _raising_report(live)
    facade = ServiceFacade(FakeService(live))

    identifier = facade.run_task("open the notes", "en")
    assert wait_for_status(facade, identifier) == TaskStatus.FAILED
    assert live.trusted_flags == [False]
    assert facade.task_status(identifier) == TaskRecord(identifier, "open the notes", TaskStatus.FAILED, "RuntimeError")
    assert access.trusted() is True


def _raising_report(live: RecordingLive) -> object:
    live.trusted_flags.append(access.trusted())
    raise RuntimeError("boom")
