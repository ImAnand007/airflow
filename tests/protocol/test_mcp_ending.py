import pytest

from runtime import me
from runtime.fast import Router
from runtime.live import LiveCommand
from runtime.live_types import LiveReport
from runtime.mcp.ending import Ending, ending_of
from runtime.mcp.enums import TaskStatus
from runtime.mcp.facade import ServiceFacade
from runtime.mcp.tasks import TaskRecord
from runtime.result import DONE, FAILED
from tests.protocol.test_mcp_facade import FakeService, wait_for_status
from tests.support.live_fakes import FakeExecutor, FakeSession
from tests.support.live_fakes import screen as screen


def run_task(text: str, statuses: dict[str, str]) -> TaskRecord:
    live = LiveCommand(FakeSession(), FakeExecutor(statuses), router=Router(), log=lambda *_: None,
                       decide=lambda note: None, forget=lambda: 0, vault_factory=lambda: me.Vault({}))
    facade = ServiceFacade(FakeService(live), mode="act")
    try:
        identifier = facade.run_task(text, "en")
        wait_for_status(facade, identifier)
        return facade.task_status(identifier)
    finally:
        live.close()


def action(status: str, detail: str = "") -> dict:
    return {"line": 'type #2 "my words"', "status": status, "detail": detail}


def test_a_task_whose_action_did_not_happen_is_not_reported_as_done() -> None:
    record = run_task("open notes", {'open_app "Notes"': FAILED})

    assert record.status == TaskStatus.FAILED
    assert record.result.startswith("failed open_app")


def test_a_task_whose_action_happened_is_reported_as_done() -> None:
    assert run_task("open notes", {}).status == TaskStatus.DONE


@pytest.mark.parametrize("report", [LiveReport(error="the planner did not answer"), LiveReport(refused=True)])
def test_a_report_with_an_error_or_a_refusal_is_a_failure(report: LiveReport) -> None:
    assert ending_of(report, is_stopped=False) == Ending(TaskStatus.FAILED, report.error)


def test_a_failed_action_that_a_later_one_recovered_is_not_a_failure() -> None:
    report = LiveReport(answer="sent", actions=[action(FAILED), action(DONE)])

    assert ending_of(report, is_stopped=False) == Ending(TaskStatus.DONE, "sent")


def test_a_failure_names_the_action_and_its_reason_without_the_words_it_typed() -> None:
    report = LiveReport(actions=[action(FAILED, "element is disabled")])

    assert ending_of(report, is_stopped=False).text == 'failed type #2 "…" element is disabled'


def test_a_stopped_command_is_stopped_even_with_an_error() -> None:
    assert ending_of(LiveReport(error="stopped"), is_stopped=True).status == TaskStatus.STOPPED
