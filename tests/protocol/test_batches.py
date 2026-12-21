import pytest

from runtime.actions import Action
from runtime.mcp.facade import ActionResult
from runtime.mcp.tools import build_tools
from runtime.result import FAILED, REFUSED, STALE, STOPPED
from tests.protocol.test_mcp_harness import FakeFacade


class UnsuccessfulPress(FakeFacade):
    def __init__(self, status: str) -> None:
        super().__init__()
        self.status = status

    def act(self, action: Action, language: str) -> ActionResult:
        """Reject the press while recording every attempted action."""
        if action.verb != "press":
            return super().act(action, language)

        self.actions.append((action.line(), language))

        return ActionResult(line=action.line(), status=self.status, is_ok=False)


@pytest.mark.parametrize("status", [FAILED, REFUSED, STALE, STOPPED])
def test_an_unsuccessful_press_stops_the_batch(status: str) -> None:
    """A later key depends on the press succeeding."""
    facade = UnsuccessfulPress(status)

    response = build_tools(facade).call({"name": "freefall_act", "arguments": {"lines": ["press #1", "key enter"]}})

    assert response["isError"]
    assert facade.actions == [("press #1", "")]


def test_a_parse_error_stops_the_batch_after_the_valid_prefix() -> None:
    """A malformed step invalidates the remaining actions."""
    facade = FakeFacade()
    lines = ["press #1", "invalid", "key enter"]

    response = build_tools(facade).call({"name": "freefall_act", "arguments": {"lines": lines}})

    assert response["isError"]
    assert facade.actions == [("press #1", "")]
