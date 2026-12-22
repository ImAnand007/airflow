import pytest

from runtime.errors import BrainError
from runtime.mcp import wire
from runtime.mcp.enums import TaskStatus
from runtime.mcp.facade import ServiceFacade
from runtime.mcp.names import OBSERVE_TOOL
from runtime.mcp.server import Server
from runtime.mcp.tools import build_tools
from tests.protocol.test_mcp_facade import wait_for_status
from tests.protocol.test_mcp_harness import Streams

MISSING_PERMISSION = "Accessibility permission is missing for this app"


class UnreadyService:
    live = None
    dry_run = False
    default_lang = "en"

    def __init__(self, error: Exception) -> None:
        self.error = error

    def build(self) -> None:
        raise self.error


def observe_error(error: Exception) -> dict:
    streams = Streams()
    streams.feed({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": OBSERVE_TOOL}})
    streams.end()
    Server(build_tools(ServiceFacade(UnreadyService(error))), streams, streams).serve()

    return streams.wait_for(lambda message: message.get("id") == 1)["error"]


@pytest.mark.parametrize("error", [PermissionError(MISSING_PERMISSION), BrainError("the local selector is missing")])
def test_the_agent_is_told_what_is_missing_when_freefall_cannot_start(error: Exception) -> None:
    assert observe_error(error) == {"code": wire.INTERNAL_ERROR, "message": str(error)}


def test_a_task_that_could_not_start_says_what_is_missing() -> None:
    facade = ServiceFacade(UnreadyService(PermissionError(MISSING_PERMISSION)))

    identifier = facade.run_task("open the notes", "en")

    assert wait_for_status(facade, identifier) == TaskStatus.FAILED
    assert facade.task_status(identifier).result == MISSING_PERMISSION


def test_an_unexpected_failure_to_start_keeps_its_message_private() -> None:
    assert observe_error(RuntimeError("/Users/someone/notes"))["message"] == "RuntimeError"


def test_a_file_the_system_refused_is_not_named() -> None:
    refused = PermissionError(13, "Permission denied", "/Users/someone/notes")

    assert "/Users/someone" not in observe_error(refused)["message"]
