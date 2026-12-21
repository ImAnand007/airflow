import base64

import pytest

from runtime.actions import Action
from runtime.fast import config
from runtime.mcp import wire
from runtime.mcp.facade import ActionResult, Observation
from runtime.mcp.tools import build_tools
from tests.protocol.test_mcp_harness import FakeFacade


class FailingFacade(FakeFacade):
    def act(self, action: Action, language: str) -> ActionResult:
        self.actions.append((action.line(), language))
        return ActionResult(line=action.line(), status="failed", is_ok=False)


class RaisingFacade(FakeFacade):
    def __init__(self) -> None:
        super().__init__()
        self.observe_attempts = 0

    def observe(self, include_picture: bool) -> Observation:
        self.observe_attempts += 1
        raise RuntimeError("screen read failed")


def call_act(facade: FakeFacade, arguments: dict) -> dict:
    return build_tools(facade).call({"name": "freefall_act", "arguments": arguments})


def test_act_without_observe_after_keeps_the_default_result_shape() -> None:
    facade = FakeFacade()

    result = call_act(facade, {"lines": ["press #1", "key enter"]})

    assert result == {"content": [{"type": "text", "text": "done press #1\ndone key enter"}], "isError": False}
    assert facade.observed == []


def test_act_with_observe_after_returns_the_observation_after_the_batch() -> None:
    facade = FakeFacade()

    result = call_act(facade, {"lines": ["press #1"], "observe_after": True})

    assert result["isError"] is False
    assert result["content"] == [
        {"type": "text", "text": "done press #1"},
        {"type": "text", "text": 'app "Fake"\n#1 button "Go"'},
    ]
    assert facade.observed == [False]


def test_act_with_observe_after_and_picture_returns_the_image_block() -> None:
    facade = FakeFacade()

    result = call_act(facade, {"lines": ["press #1"], "observe_after": True, "include_picture": True})

    assert [block["type"] for block in result["content"]] == ["text", "text", "image"]
    assert base64.b64decode(result["content"][2]["data"]) == b"\xff\xd8\xff"
    assert facade.observed == [True]


def test_a_failed_batch_never_observes_or_returns_the_screen() -> None:
    facade = FailingFacade()

    arguments = {"lines": ["press #1", "key enter"], "observe_after": True, "include_picture": True}

    result = call_act(facade, arguments)

    assert result["isError"] is True
    assert [block["type"] for block in result["content"]] == ["text"]
    assert "press #1" in result["content"][0]["text"]
    assert facade.actions == [("press #1", "")]
    assert facade.observed == []


def test_a_malformed_line_never_observes_or_returns_the_screen() -> None:
    facade = FakeFacade()

    arguments = {"lines": ["press #1", "explode"], "observe_after": True, "include_picture": True}

    result = call_act(facade, arguments)

    assert result["isError"] is True
    assert [block["type"] for block in result["content"]] == ["text"]
    assert facade.actions == [("press #1", "")]
    assert facade.observed == []


def test_a_failed_observation_keeps_the_action_results_without_repeating_the_batch() -> None:
    facade = RaisingFacade()

    result = call_act(facade, {"lines": ["press #1"], "observe_after": True, "include_picture": True})

    assert result["isError"] is True
    assert [block["type"] for block in result["content"]] == ["text"]
    assert "done press #1" in result["content"][0]["text"]
    assert "observe failed: RuntimeError" in result["content"][0]["text"]
    assert facade.actions == [("press #1", "")]
    assert facade.observe_attempts == 1


@pytest.mark.parametrize("include_picture", [True, False])
def test_include_picture_without_observe_after_is_invalid(include_picture: bool) -> None:
    facade = FakeFacade()

    with pytest.raises(wire.RpcError) as raised:
        call_act(facade, {"lines": ["press #1"], "include_picture": include_picture})

    assert raised.value.code == wire.INVALID_PARAMS
    assert facade.actions == []
    assert facade.observed == []


@pytest.mark.parametrize("arguments", [
    {"lines": ["press #1"], "observe_after": "yes"},
    {"lines": ["press #1"], "observe_after": None},
    {"lines": ["press #1"], "observe_after": True, "include_picture": "yes"},
    {"lines": ["press #1"], "observe_after": False, "include_picture": True},
])
def test_act_rejects_invalid_observe_arguments_before_acting(arguments: dict) -> None:
    facade = FakeFacade()

    with pytest.raises(wire.RpcError) as raised:
        call_act(facade, arguments)

    assert raised.value.code == wire.INVALID_PARAMS
    assert facade.actions == []
    assert facade.observed == []


def test_a_batch_longer_than_chain_lines_is_rejected_before_any_action(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(config(), "chain_lines", 2)
    facade = FakeFacade()

    with pytest.raises(wire.RpcError) as raised:
        call_act(facade, {"lines": ["press #1", "key enter", "explode"], "observe_after": True})

    assert raised.value.code == wire.INVALID_PARAMS
    assert facade.actions == []
    assert facade.observed == []


def test_a_batch_at_the_chain_lines_limit_runs_every_line(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(config(), "chain_lines", 2)
    facade = FakeFacade()

    result = call_act(facade, {"lines": ["press #1", "key enter"]})

    assert result["isError"] is False
    assert len(facade.actions) == 2


@pytest.mark.parametrize("limit", [0, -1, "2", True, None])
def test_an_invalid_chain_lines_setting_fails_before_any_action(monkeypatch: pytest.MonkeyPatch,
                                                                 limit: object) -> None:
    monkeypatch.setitem(config(), "chain_lines", limit)
    facade = FakeFacade()

    with pytest.raises(wire.RpcError) as raised:
        call_act(facade, {"lines": ["press #1"]})

    assert raised.value.code == wire.INVALID_PARAMS
    assert facade.actions == []


def test_the_act_schema_advertises_observe_after_and_its_picture() -> None:
    tools = build_tools(FakeFacade()).descriptions()
    act_schema = next(tool["inputSchema"] for tool in tools if tool["name"] == "freefall_act")

    assert set(act_schema["properties"]) == {"lines", "language", "observe_after", "include_picture"}
    assert act_schema["properties"]["observe_after"]["type"] == "boolean"
    assert act_schema["properties"]["include_picture"]["type"] == "boolean"
    assert act_schema["required"] == ["lines"]
