import base64

import pytest

from runtime.mcp import wire
from runtime.mcp.enums import Mode
from runtime.mcp.tools import build_tools
from tests.protocol.test_mcp_harness import FakeFacade


def make_table():
    return build_tools(FakeFacade())


def call(table, name, arguments=None):
    params = {"name": name}
    if arguments is not None:
        params["arguments"] = arguments
    return table.call(params)


def text_of(result: dict) -> str:
    return result["content"][0]["text"]


def test_every_tool_is_listed_with_its_schema() -> None:
    tools = make_table().descriptions()

    names = [tool["name"] for tool in tools]
    assert names == ["freefall_observe", "freefall_run_task", "freefall_task_status", "freefall_tasks",
                     "freefall_act", "freefall_judge", "freefall_stop", "freefall_set_mode"]
    for tool in tools:
        assert tool["description"]
        assert tool["inputSchema"]["type"] == "object"
        assert tool["inputSchema"]["additionalProperties"] is False


def test_observe_returns_the_screen_as_text() -> None:
    table = make_table()

    result = call(table, "freefall_observe", {})

    assert result["isError"] is False
    assert result["content"] == [{"type": "text", "text": 'app "Fake"\n#1 button "Go"'}]


def test_observe_with_a_picture_returns_a_jpeg_image_block() -> None:
    table = make_table()

    result = call(table, "freefall_observe", {"include_picture": True})

    image = result["content"][1]
    assert image["type"] == "image"
    assert image["mimeType"] == "image/jpeg"
    assert base64.b64decode(image["data"]) == b"\xff\xd8\xff"


def test_run_task_starts_a_task_and_returns_its_id() -> None:
    facade = FakeFacade()
    table = build_tools(facade)

    result = call(table, "freefall_run_task", {"text": "open the notes", "language": "en"})

    assert text_of(result) == "task-1"
    assert facade.tasks_started == [("open the notes", "en")]


def test_task_status_reports_a_known_task() -> None:
    table = make_table()
    call(table, "freefall_run_task", {"text": "open the notes"})

    result = call(table, "freefall_task_status", {"id": "task-1"})

    assert result["isError"] is False
    assert text_of(result) == "task-1 done: did open the notes"


def test_task_status_of_an_unknown_task_is_an_error() -> None:
    result = call(make_table(), "freefall_task_status", {"id": "task-9"})

    assert result["isError"] is True
    assert text_of(result) == "no task with id task-9"


def test_tasks_lists_nothing_when_none_ran() -> None:
    assert text_of(call(make_table(), "freefall_tasks", {})) == "no tasks"


def test_tasks_lists_what_ran() -> None:
    table = make_table()
    call(table, "freefall_run_task", {"text": "open the notes"})

    assert text_of(call(table, "freefall_tasks", {})) == "task-1 done: did open the notes"


def test_act_sends_every_line_through_the_facade() -> None:
    facade = FakeFacade()
    table = build_tools(facade)

    result = call(table, "freefall_act", {"lines": ["press #1", "key enter"], "language": "es"})

    assert result["isError"] is False
    assert text_of(result) == "done press #1\ndone key enter"
    assert facade.actions == [("press #1", "es"), ("key enter", "es")]


def test_act_reports_a_malformed_line_without_sending_it() -> None:
    facade = FakeFacade()
    table = build_tools(facade)

    result = call(table, "freefall_act", {"lines": ["press #1", "explode now"]})

    assert result["isError"] is True
    assert facade.actions == [("press #1", "")]
    assert "explode now" in text_of(result)


def test_judge_returns_the_answer() -> None:
    facade = FakeFacade()
    table = build_tools(facade)

    result = call(table, "freefall_judge", {"question": "is the dialog open", "language": "es"})

    assert text_of(result) == "yes"
    assert facade.questions == [("is the dialog open", "es")]


def test_stop_stops_the_facade() -> None:
    facade = FakeFacade()

    result = call(build_tools(facade), "freefall_stop", {})

    assert text_of(result) == "stopped"
    assert facade.stopped == 1


def test_stop_is_never_rejected_for_a_stray_argument() -> None:
    facade = FakeFacade()

    result = call(build_tools(facade), "freefall_stop", {"whatever": 1})

    assert text_of(result) == "stopped"
    assert facade.stopped == 1


def test_set_mode_switches_the_facade() -> None:
    facade = FakeFacade()

    result = call(build_tools(facade), "freefall_set_mode", {"mode": "guide"})

    assert text_of(result) == "mode is guide"
    assert facade.mode == Mode.GUIDE


@pytest.mark.parametrize("arguments", [
    {"mode": "dance"},
    {"mode": ""},
])
def test_set_mode_rejects_an_unknown_mode(arguments: dict) -> None:
    with pytest.raises(wire.RpcError) as raised:
        call(make_table(), "freefall_set_mode", arguments)

    assert raised.value.code == wire.INVALID_PARAMS


@pytest.mark.parametrize("params", [
    "not an object",
    [],
    {},
    {"arguments": {}},
    {"name": 3},
    {"name": "freefall_observe", "arguments": 7},
])
def test_a_malformed_tools_call_is_invalid(params) -> None:
    with pytest.raises(wire.RpcError) as raised:
        make_table().call(params)

    assert raised.value.code == wire.INVALID_PARAMS


def test_an_unknown_tool_is_invalid() -> None:
    with pytest.raises(wire.RpcError) as raised:
        call(make_table(), "freefall_dance", {})

    assert raised.value.code == wire.INVALID_PARAMS


@pytest.mark.parametrize("name,arguments", [
    ("freefall_observe", {"include_picture": "yes"}),
    ("freefall_observe", {"picture": True}),
    ("freefall_run_task", {}),
    ("freefall_run_task", {"text": 7}),
    ("freefall_run_task", {"text": "x", "language": 5}),
    ("freefall_task_status", {}),
    ("freefall_act", {"lines": []}),
    ("freefall_act", {"lines": "press #1"}),
    ("freefall_act", {"lines": [1]}),
    ("freefall_judge", {}),
])
def test_a_bad_argument_is_invalid(name: str, arguments: dict) -> None:
    with pytest.raises(wire.RpcError) as raised:
        call(make_table(), name, arguments)

    assert raised.value.code == wire.INVALID_PARAMS
