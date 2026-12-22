import json
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from itertools import count

import pytest

from runtime.mcp.enums import TaskStatus
from runtime.mcp.names import ACT_TOOL, JUDGE_TOOL, RUN_TASK_TOOL, STOP_TOOL
from runtime.mcp.server import Server
from runtime.mcp.tools import build_tools
from tests.protocol.test_mcp_cancellation import PlainStop, RevisionStop, make_facade, wait_for_status
from tests.protocol.test_mcp_harness import Streams

LONG_ACT = {"lines": ["key enter", "press #1"]}
TASK = {"text": "open the notes", "language": "en"}
QUESTION = {"question": "is it open", "language": "en"}


class Exchange:
    def __init__(self, stop: PlainStop | RevisionStop) -> None:
        self.stop = stop
        self.facade, self.live = make_facade(stop)
        self.streams = Streams()
        self.pings = count()

    def call(self, identifier: int, tool: str, arguments: dict | None = None) -> None:
        self.streams.feed(json.dumps({"jsonrpc": "2.0", "id": identifier, "method": "tools/call",
                                      "params": {"name": tool, "arguments": arguments or {}}}))

    def text(self, identifier: int) -> str:
        answer = self.streams.wait_for(lambda message: message.get("id") == identifier)

        return answer["result"]["content"][0]["text"]

    def wait_until_read(self) -> None:
        """A ping is answered on the thread that reads, so everything sent before it has arrived."""
        identifier = f"ping-{next(self.pings)}"
        self.streams.feed(json.dumps({"jsonrpc": "2.0", "id": identifier, "method": "ping"}))
        self.streams.wait_for(lambda message: message.get("id") == identifier)


@contextmanager
def behind_a_long_act(stop: PlainStop | RevisionStop) -> Iterator[Exchange]:
    exchange = Exchange(stop)
    exchange.facade.observe(False)
    server = Server(build_tools(exchange.facade), exchange.streams, exchange.streams)
    thread = threading.Thread(target=server.serve, daemon=True)
    thread.start()
    exchange.call(1, ACT_TOOL, LONG_ACT)
    assert exchange.live.ex.blocked.wait(2.0)

    try:
        yield exchange
    finally:
        exchange.live.ex.release.set()
        exchange.streams.end()
        thread.join(3.0)


@pytest.fixture(params=[PlainStop, RevisionStop])
def stop(request: pytest.FixtureRequest) -> PlainStop | RevisionStop:
    return request.param()


def stop_by_the_agent(exchange: Exchange) -> None:
    exchange.call(9, STOP_TOOL)
    assert exchange.text(9) == "stopped"


def stop_by_the_person(exchange: Exchange) -> None:
    exchange.wait_until_read()
    exchange.stop.set()


@pytest.mark.parametrize("raise_stop", [stop_by_the_agent, stop_by_the_person])
def test_a_task_waiting_behind_a_long_act_does_not_start_after_a_stop(
        stop: PlainStop | RevisionStop, raise_stop: Callable[[Exchange], None]) -> None:
    with behind_a_long_act(stop) as exchange:
        exchange.call(2, RUN_TASK_TOOL, TASK)
        raise_stop(exchange)
        exchange.live.ex.release.set()

        status = wait_for_status(exchange.facade, exchange.text(2))

    assert status == TaskStatus.STOPPED
    assert exchange.live.started_count == 0
    assert stop.is_set() is True


@pytest.mark.parametrize("raise_stop", [stop_by_the_agent, stop_by_the_person])
def test_a_question_waiting_behind_a_long_act_is_not_asked_after_a_stop(
        stop: PlainStop | RevisionStop, raise_stop: Callable[[Exchange], None]) -> None:
    with behind_a_long_act(stop) as exchange:
        exchange.call(2, JUDGE_TOOL, QUESTION)
        raise_stop(exchange)
        exchange.live.ex.release.set()

        assert exchange.text(2) == ""

    assert exchange.live.started_count == 0


@pytest.mark.parametrize("raise_stop", [stop_by_the_agent, stop_by_the_person])
def test_a_task_that_arrives_after_the_stop_runs_when_its_turn_comes(
        stop: PlainStop | RevisionStop, raise_stop: Callable[[Exchange], None]) -> None:
    with behind_a_long_act(stop) as exchange:
        raise_stop(exchange)
        exchange.call(2, RUN_TASK_TOOL, TASK)
        exchange.wait_until_read()
        exchange.live.ex.release.set()

        status = wait_for_status(exchange.facade, exchange.text(2))

    assert status == TaskStatus.DONE
    assert stop.is_set() is False


def test_a_task_and_a_question_with_no_stop_run_after_the_long_act(stop: PlainStop | RevisionStop) -> None:
    with behind_a_long_act(stop) as exchange:
        exchange.call(2, RUN_TASK_TOOL, TASK)
        exchange.call(3, JUDGE_TOOL, QUESTION)
        exchange.live.ex.release.set()

        assert exchange.text(3) == exchange.live.answer
        assert wait_for_status(exchange.facade, exchange.text(2)) == TaskStatus.DONE


def test_what_arrives_after_the_stop_runs_though_a_stopped_task_waited_before_it(
        stop: PlainStop | RevisionStop) -> None:
    with behind_a_long_act(stop) as exchange:
        exchange.call(2, RUN_TASK_TOOL, TASK)
        stop_by_the_agent(exchange)
        exchange.call(3, JUDGE_TOOL, QUESTION)
        exchange.call(4, RUN_TASK_TOOL, TASK)
        exchange.live.ex.release.set()

        assert exchange.text(3) == exchange.live.answer
        assert wait_for_status(exchange.facade, exchange.text(4)) == TaskStatus.DONE
        assert wait_for_status(exchange.facade, exchange.text(2)) == TaskStatus.STOPPED

    assert stop.is_set() is False
