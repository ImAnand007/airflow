from types import SimpleNamespace

from runtime.executor import Executor
from runtime.mcp.facade import ServiceFacade
from runtime.mcp.names import ACT_TOOL, STOP_TOOL
from runtime.mcp.tools import ToolTable, build_tools
from runtime.stopflag import StopFlag
from tests.protocol.test_mcp_server import Harness
from tests.support import axfakes as F

ACT = {"name": ACT_TOOL, "arguments": {"lines": ["scroll down"]}}
STOP = {"name": STOP_TOOL}


def make_tools() -> tuple[ToolTable, StopFlag]:
    reader = F.FakeReader(F.CountingAX(F.heavy_page()))
    executor = Executor(reader, dry_run=True)
    live = SimpleNamespace(ex=executor, session=SimpleNamespace(reader=reader))
    service = SimpleNamespace(live=live, dry_run=True, default_lang="en")

    return build_tools(ServiceFacade(service)), executor.stop


def test_actions_sent_after_a_stop_of_the_agent_run_again() -> None:
    tools, stop = make_tools()
    tools.call(STOP)

    result = tools.call(ACT)

    assert result["isError"] is False
    assert stop.is_set() is False


def test_actions_that_arrived_before_the_stop_do_not_run_after_it() -> None:
    tools, stop = make_tools()
    arrival = tools.arrive()
    tools.call(STOP)

    result = tools.call(ACT, arrival)

    assert result["isError"] is True
    assert stop.is_set() is True


def test_a_stop_of_the_person_is_never_cleared_by_later_actions() -> None:
    tools, stop = make_tools()
    stop.set()

    assert tools.call(ACT)["isError"] is True
    assert stop.is_set() is True


def test_a_stop_of_the_person_before_or_after_the_one_of_the_agent_stays() -> None:
    before, stop_before = make_tools()
    stop_before.set()
    before.call(STOP)
    after, stop_after = make_tools()
    after.call(STOP)
    stop_after.set()

    assert before.call(ACT)["isError"] is True
    assert after.call(ACT)["isError"] is True


def test_the_server_marks_a_request_when_it_is_read_not_when_its_turn_comes() -> None:
    with Harness() as harness:
        harness.facade.block_tasks = True
        harness.call_tool(1, "freefall_run_task", {"text": "open the notes"})
        assert harness.facade.running.wait(2.0)
        harness.call_tool(2, ACT_TOOL, ACT["arguments"])

        harness.call_tool(3, STOP_TOOL)
        harness.response(2)

    assert harness.facade.resumed == [0]
