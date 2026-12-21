import time
from types import SimpleNamespace

from runtime import target as command_target
from runtime.actions import parse_line
from runtime.mcp.enums import Mode, TaskStatus
from runtime.mcp.facade import Facade, ServiceFacade
from runtime.result import Result
from tests.support import axfakes as F


class FakeStop:
    def __init__(self) -> None:
        self.flag = False

    def set(self) -> None:
        self.flag = True

    def clear(self) -> None:
        self.flag = False

    def is_set(self) -> bool:
        return self.flag


class FakeExecutor:
    def __init__(self) -> None:
        self.stop = FakeStop()
        self.dry_run = False
        self.ran: list[tuple[str, str]] = []

    def run(self, action, snapshot, language: str, wait: bool = True) -> Result:
        self.ran.append((action.line(), language))
        return Result("done", action.line(), detail="ok")


class FakeLive:
    def __init__(self, answer: str = "the note is open", reader: object | None = None) -> None:
        self.ex = FakeExecutor()
        self.session = SimpleNamespace(reader=reader)
        self.answer = answer
        self.started = 0
        self.finished: list[tuple[str, str]] = []
        self.last_site = "https://example.org"

    def start(self) -> None:
        self.started += 1

    def speech_started(self) -> None:
        pass

    def finish(self, text: str, language: str) -> object:
        self.finished.append((text, language))
        return SimpleNamespace(answer=self.answer, error="")


class FakeService:
    def __init__(self, live: FakeLive) -> None:
        self.live = live
        self.dry_run = False
        self.default_lang = "en"
        self.builds = 0

    def build(self) -> None:
        self.builds += 1


def make_facade(answer: str = "the note is open") -> tuple[ServiceFacade, FakeLive]:
    reader = F.FakeReader(F.CountingAX(F.heavy_page()))
    live = FakeLive(answer, reader)
    return ServiceFacade(FakeService(live)), live


def wait_for_status(facade: ServiceFacade, identifier: str) -> str:
    for _ in range(200):
        record = facade.task_status(identifier)
        if record is not None and record.status != TaskStatus.RUNNING:
            return record.status
        time.sleep(0.005)
    raise AssertionError("the task never finished")


def test_the_service_facade_satisfies_the_facade_protocol() -> None:
    assert isinstance(ServiceFacade(FakeService(FakeLive())), Facade)


def test_run_task_returns_an_id_and_records_the_answer() -> None:
    facade, live = make_facade()

    identifier = facade.run_task("open the notes", "es")

    assert identifier == "task-1"
    assert wait_for_status(facade, identifier) == TaskStatus.DONE
    assert facade.task_status(identifier).result == "the note is open"
    assert live.finished == [("open the notes", "es")]


def test_a_task_that_was_stopped_is_recorded_as_stopped() -> None:
    facade, live = make_facade()
    live.finish = lambda text, language: _stopping_report(live)

    identifier = facade.run_task("scroll down", "")

    assert wait_for_status(facade, identifier) == TaskStatus.STOPPED


def test_judge_answers_with_the_report() -> None:
    facade, live = make_facade("yes")

    assert facade.judge("is the dialog open", "en") == "yes"
    assert live.finished == [("is the dialog open", "en")]


def test_act_runs_the_line_through_the_executor() -> None:
    facade, live = make_facade()

    outcome = facade.act(parse_line("press #1"), "es")

    assert outcome.status == "done"
    assert outcome.is_ok is True
    assert live.ex.ran == [("press #1", "es")]


def test_guide_mode_does_not_touch_the_executor() -> None:
    facade, live = make_facade()

    facade.set_mode("guide")
    outcome = facade.act(parse_line("press #1"), "es")

    assert outcome.status == "guide"
    assert live.ex.ran == []
    assert live.ex.dry_run is True


def test_act_mode_leaves_the_executor_out_of_dry_run() -> None:
    facade, live = make_facade()

    facade.set_mode("act")

    assert live.ex.dry_run is False


def test_stop_sets_the_executor_stop_flag_without_the_lock() -> None:
    facade, live = make_facade()

    facade.stop()

    assert live.ex.stop.is_set() is True


def _stopping_report(live: FakeLive) -> object:
    live.ex.stop.set()
    return SimpleNamespace(answer="", error="")


def test_a_task_releases_the_target_when_it_ends() -> None:
    facade, live = make_facade()
    live.finish = lambda text, language: _installing_report(live.session.reader)

    try:
        identifier = facade.run_task("open the notes", "en")

        assert wait_for_status(facade, identifier) == TaskStatus.DONE
        assert command_target.current() is None
    finally:
        command_target.clear()


def _installing_report(reader: object) -> object:
    command_target.pin_window(reader)
    assert command_target.current() is not None
    return SimpleNamespace(answer="", error="")
