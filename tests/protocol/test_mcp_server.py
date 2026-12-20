import io
import threading

from runtime.mcp import wire
from runtime.mcp.server import PROTOCOL_VERSION, SERVER_NAME, Server
from runtime.mcp.tools import build_tools
from tests.protocol.test_mcp_harness import FakeFacade, Streams


class Harness:
    def __init__(self, facade: FakeFacade | None = None) -> None:
        self.facade = facade if facade is not None else FakeFacade()
        self.streams = Streams()
        self.errors = io.StringIO()
        self.server = Server(build_tools(self.facade), self.streams, self.streams, error_writer=self.errors)
        self.thread = threading.Thread(target=self.server.serve, daemon=True)

    def __enter__(self) -> "Harness":
        self.thread.start()
        return self

    def __exit__(self, *_) -> None:
        self.streams.end()
        self.thread.join(3)
        assert not self.thread.is_alive()

    def request(self, identifier, method: str, params=None) -> None:
        message: dict = {"jsonrpc": "2.0", "id": identifier, "method": method}
        if params is not None:
            message["params"] = params
        self.streams.feed(message)

    def notify(self, method: str, params=None) -> None:
        message: dict = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            message["params"] = params
        self.streams.feed(message)

    def call_tool(self, identifier, name: str, arguments=None) -> None:
        params: dict = {"name": name}
        if arguments is not None:
            params["arguments"] = arguments
        self.request(identifier, "tools/call", params)

    def response(self, identifier, timeout: float = 3.0) -> dict:
        return self.streams.wait_for(lambda message: message.get("id") == identifier, timeout)


def test_initialize_reports_the_protocol_the_capabilities_and_the_server() -> None:
    with Harness() as harness:
        harness.request(1, "initialize", {"protocolVersion": PROTOCOL_VERSION, "capabilities": {}})

        result = harness.response(1)["result"]

    assert result["protocolVersion"] == PROTOCOL_VERSION
    assert result["capabilities"] == {"tools": {}}
    assert result["serverInfo"]["name"] == SERVER_NAME
    assert result["serverInfo"]["version"]


def test_an_initialized_notification_is_never_answered() -> None:
    with Harness() as harness:
        harness.notify("notifications/initialized")
        harness.request(1, "ping")

        harness.response(1)

        assert [message["id"] for message in harness.streams.messages()] == [1]


def test_ping_answers_an_empty_result() -> None:
    with Harness() as harness:
        harness.request(1, "ping")

        assert harness.response(1)["result"] == {}


def test_an_unknown_method_is_answered_with_method_not_found() -> None:
    with Harness() as harness:
        harness.request(1, "tools/dance")

        error = harness.response(1)["error"]

    assert error["code"] == wire.METHOD_NOT_FOUND


def test_tools_list_returns_every_tool_with_a_schema() -> None:
    with Harness() as harness:
        harness.request(1, "tools/list")

        tools = harness.response(1)["result"]["tools"]

    assert [tool["name"] for tool in tools][0] == "freefall_observe"
    assert len(tools) == 8
    assert all(tool["inputSchema"]["additionalProperties"] is False for tool in tools)


def test_a_tool_call_returns_its_content() -> None:
    with Harness() as harness:
        harness.call_tool(1, "freefall_observe", {})

        result = harness.response(1)["result"]

    assert result["isError"] is False
    assert result["content"][0]["type"] == "text"


def test_a_tool_call_over_the_protocol_stops_the_facade() -> None:
    with Harness() as harness:
        harness.call_tool(1, "freefall_stop", {})

        harness.response(1)

    assert harness.facade.stopped == 1


def test_a_tool_call_without_a_name_is_invalid() -> None:
    with Harness() as harness:
        harness.request(1, "tools/call", {"arguments": {}})

        assert harness.response(1)["error"]["code"] == wire.INVALID_PARAMS


def test_a_tool_call_with_unknown_arguments_is_invalid() -> None:
    with Harness() as harness:
        harness.call_tool(1, "freefall_tasks", {"limit": 1})

        assert harness.response(1)["error"]["code"] == wire.INVALID_PARAMS


def test_a_tool_call_without_parameters_is_invalid() -> None:
    with Harness() as harness:
        harness.request(1, "tools/call")

        assert harness.response(1)["error"]["code"] == wire.INVALID_PARAMS


def test_an_oversized_message_is_a_parse_error_and_the_server_keeps_serving() -> None:
    with Harness() as harness:
        harness.streams.feed('{"jsonrpc":"2.0","id":1,"method":"x","params":"' + "x" * wire.MAX_MESSAGE_BYTES + '"}')
        harness.request(2, "ping")

        error = harness.streams.wait_for(lambda message: "error" in message)
        assert error["id"] is None
        assert error["error"]["code"] == wire.PARSE_ERROR
        assert harness.response(2)["result"] == {}


def test_a_task_can_be_stopped_while_it_is_still_running() -> None:
    with Harness() as harness:
        harness.facade.block_tasks = True
        harness.call_tool(1, "freefall_run_task", {"text": "open the notes"})
        assert harness.facade.running.wait(2.0)

        harness.call_tool(2, "freefall_stop", {})

        stop = harness.response(2, timeout=1.0)
        started = harness.response(1)

    assert stop["result"]["content"][0]["text"] == "stopped"
    assert started["result"]["content"][0]["text"] == "task-1"
    identifiers = [message["id"] for message in harness.streams.messages()]
    assert identifiers.index(2) < identifiers.index(1)


def test_ping_is_answered_while_a_task_is_running() -> None:
    with Harness() as harness:
        harness.facade.block_tasks = True
        harness.call_tool(1, "freefall_run_task", {"text": "open the notes"})
        assert harness.facade.running.wait(2.0)

        harness.request(2, "ping")

        assert harness.response(2, timeout=1.0)["result"] == {}

        harness.call_tool(3, "freefall_stop", {})
        harness.response(1)
