import time
from types import SimpleNamespace

from runtime.actions import Action, parse_line
from runtime.chain import STALE_CHAIN
from runtime.mcp.enums import TaskStatus
from runtime.mcp.facade import ServiceFacade
from runtime.mcp.tools import build_tools
from runtime.result import DRY, Result, STALE
from runtime.revision import STALE_READ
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
    def __init__(self, on_line=None, result_factory=None) -> None:
        self.stop = FakeStop()
        self.dry_run = False
        self.ran: list[str] = []
        self.on_line = on_line
        self.result_factory = result_factory

    def run(self, action: Action, snapshot: object, language: str, wait: bool = True) -> Result:
        self.ran.append(action.line())
        if self.on_line is not None:
            self.on_line(action, snapshot)
        if self.result_factory is not None:
            return self.result_factory(action, snapshot)
        return Result("done", action.line(), detail="ok")


class MutableReader(F.FakeReader):
    def __init__(self, ax: F.CountingAX, app: dict | None = None) -> None:
        super().__init__(ax)
        self.app = dict(app or F.APP)

    def front(self) -> dict:
        return dict(self.app)

    def actual_front(self) -> dict:
        return dict(self.app)


class FakeLive:
    def __init__(self, reader: object, executor: FakeExecutor) -> None:
        self.ex = executor
        self.session = SimpleNamespace(reader=reader)
        self.started = 0

    def start(self) -> None:
        self.started += 1

    def speech_started(self) -> None:
        pass

    def finish(self, text: str, language: str) -> object:
        return SimpleNamespace(answer="ok", error="")


class FakeService:
    def __init__(self, live: FakeLive) -> None:
        self.live = live
        self.dry_run = False
        self.default_lang = "en"

    def build(self) -> None:
        pass


def page() -> dict[str, dict]:
    return {
        "app": {"AXFocusedWindow": "window", "AXMenuBar": None},
        "window": {"AXRole": "AXWindow", "AXSubrole": "AXStandardWindow", "AXTitle": "Page",
                   "AXFrame": [0, 0, 800, 600], "AXChildren": ["go", "other", "web"]},
        "go": {"AXRole": "AXButton", "AXTitle": "Go", "AXFrame": [10, 10, 80, 22]},
        "other": {"AXRole": "AXButton", "AXTitle": "Other", "AXFrame": [10, 40, 80, 22]},
        "web": {"AXRole": "AXWebArea", "AXFrame": [0, 100, 800, 500],
                "AXURL": "https://example.org/", "AXChildren": []},
    }


def make_facade(on_line=None, result_factory=None):
    nodes = page()
    reader = MutableReader(F.CountingAX(nodes))
    executor = FakeExecutor(on_line, result_factory)
    facade = ServiceFacade(FakeService(FakeLive(reader, executor)), mode="act")
    return facade, executor, reader, nodes


def element_id(text: str, label: str) -> int:
    for line in text.splitlines():
        if f'"{label}"' in line and line.startswith("#"):
            return int(line.split()[0][1:])
    raise AssertionError(f"no element labelled {label}")


def call_act(facade: ServiceFacade, lines: list[str], observe_after: bool = False) -> dict:
    return build_tools(facade).call({
        "name": "freefall_act",
        "arguments": {"lines": lines, "observe_after": observe_after},
    })


def wait_for_status(facade: ServiceFacade, identifier: str) -> str:
    for _ in range(200):
        record = facade.task_status(identifier)
        if record is not None and record.status != TaskStatus.RUNNING:
            return record.status
        time.sleep(0.005)
    raise AssertionError("the task never finished")


def test_a_first_line_without_a_prior_observation_still_runs() -> None:
    facade, executor, _, _ = make_facade()

    outcome = facade.act(parse_line("press #1"), "en")

    assert outcome.is_ok is True
    assert executor.ran == ["press #1"]


def test_an_element_that_changed_since_the_observation_is_rejected_before_dispatch() -> None:
    facade, executor, _, nodes = make_facade()
    go = element_id(facade.observe(False).text, "Go")
    nodes["go"]["AXTitle"] = "Changed"

    outcome = facade.act(parse_line(f"press #{go}"), "en")

    assert outcome.status == STALE
    assert outcome.detail == STALE_READ
    assert outcome.is_ok is False
    assert executor.ran == []


def test_a_drag_checks_both_element_ids_since_the_observation() -> None:
    facade, executor, _, nodes = make_facade()
    text = facade.observe(False).text
    go, other = element_id(text, "Go"), element_id(text, "Other")
    nodes["other"]["AXTitle"] = "Moved"

    outcome = facade.act(parse_line(f"drag #{go} #{other}"), "en")

    assert outcome.status == STALE
    assert executor.ran == []


def test_a_targetless_line_is_rejected_when_the_destination_changes_unexpectedly() -> None:
    facade, executor, reader, _ = make_facade()

    def switch_app(action: Action, snapshot: object) -> None:
        reader.app = {"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 77, "path": "/Applications/Notes.app"}

    executor.on_line = switch_app

    result = call_act(facade, ["press #1", "key enter"])

    assert result["isError"] is True
    assert STALE_CHAIN in result["content"][0]["text"]
    assert executor.ran == ["press #1"]


def test_a_targetless_line_follows_an_explicit_navigation() -> None:
    facade, executor, _, nodes = make_facade()
    executor.on_line = lambda action, snapshot: nodes["web"].update(AXURL="https://example.org/new")
    executor.result_factory = lambda action, snapshot: Result("done", action.line(), target_app="/Applications/Safari.app",
                                                              new_tab=True)

    result = call_act(facade, ['open_url "https://example.org/new" tab', "key cmd+f"])

    assert result["isError"] is False
    assert executor.ran == ['open_url "https://example.org/new" tab', "key cmd+f"]


def test_a_reported_new_tab_that_stays_on_the_old_document_stops_the_chain() -> None:
    facade, executor, _, _ = make_facade()
    executor.result_factory = lambda action, snapshot: Result("done", action.line(),
                                                              target_app="/Applications/Safari.app", new_tab=True)

    result = call_act(facade, ['open_url "https://example.org/" tab', "key cmd+f"])

    assert result["isError"] is True
    assert STALE_CHAIN in result["content"][0]["text"]
    assert executor.ran == ['open_url "https://example.org/" tab']


def test_a_reported_target_app_that_is_not_in_front_stops_the_chain() -> None:
    facade, executor, reader, _ = make_facade()
    reader.app = {"name": "Other", "bundle_id": "com.example.Other", "pid": 88,
                  "path": "/Applications/Other.app"}
    executor.result_factory = lambda action, snapshot: Result("done", action.line(),
                                                              target_app="/Applications/Notes.app")

    result = call_act(facade, ['open_app "Notes"', "key cmd+f"])

    assert result["isError"] is True
    assert executor.ran == ['open_app "Notes"']


def test_a_post_act_observation_replaces_the_old_reference() -> None:
    facade, executor, _, nodes = make_facade()
    go = element_id(facade.observe(False).text, "Go")
    executor.on_line = lambda action, snapshot: nodes["go"].update(AXTitle="Stop")

    result = call_act(facade, [f"press #{go}"], observe_after=True)
    assert result["isError"] is False
    assert "Stop" in result["content"][1]["text"]

    nodes["go"]["AXTitle"] = "Back"
    outcome = facade.act(parse_line(f"press #{go}"), "en")

    assert outcome.status == STALE


def test_an_action_without_a_post_act_observation_does_not_reuse_the_old_reference() -> None:
    facade, executor, _, nodes = make_facade()
    go = element_id(facade.observe(False).text, "Go")
    executor.on_line = lambda action, snapshot: nodes["go"].update(AXTitle="Stop")

    first = facade.act(parse_line(f"press #{go}"), "en")
    second = facade.act(parse_line(f"press #{go}"), "en")

    assert first.is_ok is True
    assert second.status == STALE
    assert executor.ran == [f"press #{go}"]


def test_a_mode_transition_clears_the_observed_reference() -> None:
    facade, executor, _, nodes = make_facade()
    go = element_id(facade.observe(False).text, "Go")
    nodes["go"]["AXTitle"] = "Changed"
    facade.set_mode("dry-run")
    facade.set_mode("act")

    outcome = facade.act(parse_line(f"press #{go}"), "en")

    assert outcome.is_ok is True


def test_a_task_transition_clears_the_observed_reference() -> None:
    facade, executor, _, nodes = make_facade()
    go = element_id(facade.observe(False).text, "Go")
    nodes["go"]["AXTitle"] = "Changed"

    identifier = facade.run_task("open the notes", "en")

    assert wait_for_status(facade, identifier) == TaskStatus.DONE
    outcome = facade.act(parse_line(f"press #{go}"), "en")
    assert outcome.is_ok is True


def test_guide_mode_and_dry_run_do_not_stop_the_batch() -> None:
    facade, executor, _, _ = make_facade()
    facade.set_mode("guide")
    guide = facade.act(parse_line("press #1"), "en")
    facade.set_mode("dry-run")
    executor.result_factory = lambda action, snapshot: Result(DRY, action.line())

    result = call_act(facade, ['open_url "https://example.org/new" tab', "key cmd+f"])

    assert guide.status == "guide"
    assert executor.ran == ['open_url "https://example.org/new" tab', "key cmd+f"]
    assert result["isError"] is False


def test_a_dry_run_executor_that_reports_done_does_not_stop_a_navigation_batch() -> None:
    facade, executor, _, _ = make_facade()
    facade.set_mode("dry-run")
    executor.result_factory = lambda action, snapshot: Result("done", action.line())

    result = call_act(facade, ['open_url "https://example.org/new" tab', "key cmd+f"])

    assert result["isError"] is False
    assert len(executor.ran) == 2


def test_a_stale_rejection_and_an_action_leave_the_stop_flag_alone() -> None:
    facade, executor, _, nodes = make_facade()
    go = element_id(facade.observe(False).text, "Go")
    nodes["go"]["AXTitle"] = "Changed"
    executor.stop.set()

    stale = facade.act(parse_line(f"press #{go}"), "en")

    assert stale.status == STALE
    assert executor.stop.is_set() is True
