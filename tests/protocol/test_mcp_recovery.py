from __future__ import annotations

from collections.abc import Iterator

import pytest

from runtime import me
from runtime.actions import Action, parse
from runtime.live import LiveCommand
from runtime.live_results import is_finished_by_planner
from runtime.mcp.enums import TaskStatus
from runtime.mcp.facade import ServiceFacade
from runtime.mcp.tasks import TaskRecord
from runtime.planner import Call
from runtime.result import DONE, FAILED, STALE
from runtime.session_types import Report
from tests.protocol.test_mcp_facade import FakeService, wait_for_status
from tests.support.live_fakes import FakeExecutor, FakeReader, FakeRouter
from tests.support.live_fakes import screen as screen
from tests.support.longtask_fakes import BoardSession, Planner

REQUEST = "take care of it"


class Selector:
    cloud = False

    def __init__(self, replies: list[str]) -> None:
        self.replies, self.last = list(replies), Call()

    def plan(self, lang: str, transcript: str, snap: object, history: list[str]) -> Iterator[Action]:
        """Give the next scripted reply, then wait."""
        self.last = Call()
        yield from parse(self.replies.pop(0) if self.replies else "wait")


def session_of(brain: Selector | Planner, executor: FakeExecutor) -> BoardSession:
    session = BoardSession(brain, rounds=4)
    session.ex, session.reader = executor, FakeReader()

    return session


def run_task(statuses: dict[str, str], local: list[str], cloud: list[str] | None = None,
             intent: str = "press") -> TaskRecord:
    executor = FakeExecutor(statuses)
    planner = session_of(Planner(cloud), executor) if cloud is not None else None
    live = LiveCommand(session_of(Selector(local), executor), executor, cloud=planner, log=lambda *_: None,
                       router=FakeRouter({REQUEST: [(0, intent, "brain", None, REQUEST)]}),
                       decide=lambda note: None, forget=lambda: 0, vault_factory=lambda: me.Vault({}))
    facade = ServiceFacade(FakeService(live), mode="act")
    try:
        identifier = facade.run_task(REQUEST, "en")
        wait_for_status(facade, identifier)
        return facade.task_status(identifier)
    finally:
        live.close()


@pytest.mark.parametrize("plans", [
    {"local": ["press #1\npress #2", "done"]},
    {"local": ["wait"], "cloud": ["press #1", "press #2", "done"]},
])
def test_a_task_finished_on_a_fresh_read_after_a_stale_line_is_done(plans: dict[str, list[str]]) -> None:
    record = run_task({"press #1": DONE, "press #2": STALE}, **plans)

    assert record.status == TaskStatus.DONE
    assert "press #2" not in record.result


def test_a_task_the_planner_answers_and_finishes_after_a_local_press_failed_is_done() -> None:
    record = run_task({"press #1": FAILED}, local=["press #1"], cloud=['answer "it was already sent"\ndone'])

    assert record == TaskRecord(record.identifier, REQUEST, TaskStatus.DONE, "it was already sent")


def test_a_local_press_that_failed_is_a_failure_when_no_planner_finished_the_task() -> None:
    record = run_task({"press #1": FAILED}, local=["press #1", "wait", "done"])

    assert record.status == TaskStatus.FAILED
    assert record.result == "failed press #1"


def test_a_planner_that_never_got_its_action_done_is_a_failure() -> None:
    record = run_task({"press #1": FAILED}, local=["wait"], cloud=["press #1", "done"])

    assert record.status == TaskStatus.FAILED


def test_a_search_that_could_not_be_sent_after_the_planner_finished_is_a_failure() -> None:
    record = run_task({"key enter": FAILED}, local=["wait"], cloud=['type #1 "pottery"', "done"], intent="search")

    assert record.status == TaskStatus.FAILED
    assert record.result == "failed key enter"


def test_a_result_pressed_without_a_planner_that_failed_is_a_failure() -> None:
    report = Report(lang="en", transcript=REQUEST, finished=True, actions=[{"line": "press #1", "status": FAILED}])

    assert not is_finished_by_planner(report)
