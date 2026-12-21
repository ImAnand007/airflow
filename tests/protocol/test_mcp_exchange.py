import base64
import io
import threading

import pytest

from runtime.mcp import wire
from runtime.mcp.facade import Observation
from runtime.mcp.server import Server
from runtime.mcp.tools import build_tools
from tests.protocol.test_mcp_harness import FakeFacade, Streams


class FailingObservationFacade(FakeFacade):
    def __init__(self) -> None:
        super().__init__()
        self.observe_attempts = 0

    def observe(self, include_picture: bool) -> Observation:
        self.observe_attempts += 1
        raise RuntimeError("screen read failed")


class ServerExchange:
    def __init__(self, facade: FakeFacade | None = None) -> None:
        self.facade = facade if facade is not None else FakeFacade()
        self.streams = Streams()
        self.errors = io.StringIO()
        self.server = Server(build_tools(self.facade), self.streams, self.streams, error_writer=self.errors)
        self.thread = threading.Thread(target=self.server.serve, daemon=True)

    def __enter__(self) -> "ServerExchange":
        self.thread.start()
        return self

    def __exit__(self, *_) -> None:
        self.streams.end()
        self.thread.join(3)
        assert not self.thread.is_alive()

    def call_tool(self, identifier: int, name: str, arguments: dict) -> None:
        self.streams.feed({
            "jsonrpc": "2.0",
            "id": identifier,
            "method": "tools/call",
            "params": {"name": name, "arguments": arguments},
        })

    def response(self, identifier: int, timeout: float = 3.0) -> dict:
        return self.streams.wait_for(lambda message: message.get("id") == identifier, timeout)


def response_identifiers(exchange: ServerExchange) -> list[object]:
    return [message.get("id") for message in exchange.streams.messages()]


def test_combined_act_and_observation_answers_once_with_ordered_outcomes_and_screen() -> None:
    with ServerExchange() as exchange:
        exchange.call_tool(1, "freefall_act", {"lines": ["press #1", "key enter"], "observe_after": True})
        response = exchange.response(1)

    assert response["result"] == {
        "content": [
            {"type": "text", "text": "done press #1\ndone key enter"},
            {"type": "text", "text": 'app "Fake"\n#1 button "Go"'},
        ],
        "isError": False,
    }
    assert exchange.facade.actions == [("press #1", ""), ("key enter", "")]
    assert exchange.facade.observed == [False]
    assert response_identifiers(exchange) == [1]


def test_combined_act_with_picture_appends_one_image_after_the_screen() -> None:
    with ServerExchange() as exchange:
        exchange.call_tool(1, "freefall_act", {
            "lines": ["press #1"],
            "observe_after": True,
            "include_picture": True,
        })
        response = exchange.response(1)

    content = response["result"]["content"]
    assert [block["type"] for block in content] == ["text", "text", "image"]
    assert content[0]["text"] == "done press #1"
    assert content[1]["text"] == 'app "Fake"\n#1 button "Go"'
    assert base64.b64decode(content[2]["data"]) == b"\xff\xd8\xff"
    assert exchange.facade.actions == [("press #1", "")]
    assert exchange.facade.observed == [True]
    assert response_identifiers(exchange) == [1]


def test_observation_failure_after_act_answers_once_without_repeating_actions() -> None:
    facade = FailingObservationFacade()
    with ServerExchange(facade) as exchange:
        exchange.call_tool(1, "freefall_act", {
            "lines": ["press #1"],
            "observe_after": True,
            "include_picture": True,
        })
        response = exchange.response(1)

    assert response["result"]["isError"] is True
    assert response["result"]["content"] == [
        {"type": "text", "text": "done press #1\nobserve failed: RuntimeError"},
    ]
    assert facade.actions == [("press #1", "")]
    assert facade.observe_attempts == 1
    assert response_identifiers(exchange) == [1]


def test_separate_act_and_observe_calls_keep_their_original_shapes() -> None:
    with ServerExchange() as exchange:
        exchange.call_tool(1, "freefall_act", {"lines": ["press #1"]})
        act_response = exchange.response(1)
        exchange.call_tool(2, "freefall_observe", {})
        observe_response = exchange.response(2)

    assert act_response["result"] == {
        "content": [{"type": "text", "text": "done press #1"}],
        "isError": False,
    }
    assert observe_response["result"] == {
        "content": [{"type": "text", "text": 'app "Fake"\n#1 button "Go"'}],
        "isError": False,
    }
    assert exchange.facade.actions == [("press #1", "")]
    assert exchange.facade.observed == [False]
    assert response_identifiers(exchange) == [1, 2]


@pytest.mark.parametrize("arguments", [
    {"lines": ["press #1"], "include_picture": True},
    {"lines": ["press #1"], "observe_after": True, "include_picture": "yes"},
    {"lines": ["press #1"], "observe_after": True, "include_picture": True, "extra": True},
])
def test_invalid_act_requests_answer_with_an_error_and_take_no_picture(arguments: dict) -> None:
    with ServerExchange() as exchange:
        exchange.call_tool(1, "freefall_act", arguments)
        response = exchange.response(1)

    assert response["error"]["code"] == wire.INVALID_PARAMS
    assert "result" not in response
    assert exchange.facade.actions == []
    assert exchange.facade.observed == []
    assert response_identifiers(exchange) == [1]
