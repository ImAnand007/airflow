from __future__ import annotations

from collections.abc import Callable

from runtime.executor import FAILED, REFUSED, STOPPED, Result
from runtime.fast import BRAIN
from runtime.live import LiveCommand
from runtime.me import Vault
from runtime.plancache import Plan

from tests.support.live_fakes import FakeExecutor, FakeRouter, FakeSession, FinishedCloud, action


TEXT = "go to my profile"
START_URL = "https://github.com/"
END_URL = "https://github.com/octocat"
REPLAY_LINE = f'open_url "{END_URL}"'
APP = "com.apple.Safari"


class BrowserAccessibility:
    def __init__(self, reader: BrowserReader) -> None:
        self.reader = reader

    def app_element(self, pid: int) -> int:
        return pid

    def attr_raw(self, handle: object, name: str) -> object:
        if handle == 1 and name in ("AXFocusedWindow", "AXMainWindow"):
            return "window"
        return None

    def attr(self, handle: object, name: str) -> object:
        if handle == "window" and name == "AXDocument":
            return self.reader.url
        return None


class BrowserReader:
    def __init__(self, url: str) -> None:
        self.url = url
        self.ax = BrowserAccessibility(self)
        self.on_pump: Callable[[], None] | None = None
        self.pumps = 0

    def front(self) -> dict[str, object]:
        return {"name": "Safari", "bundle_id": APP, "path": "/Applications/Safari.app", "pid": 1}

    def pump(self, seconds: float) -> None:
        self.pumps += 1
        if self.on_pump is not None:
            self.on_pump()


class RememberingRouter(FakeRouter):
    def __init__(self, table: dict, remembers: bool = True) -> None:
        super().__init__(table)
        self.remembers_requests = remembers

    def remembers(self, text: str, code: str) -> bool:
        return self.remembers_requests


class FakePlans:
    def __init__(self, plan: Plan | None = None) -> None:
        self.plan = plan
        self.learned: list[dict] = []
        self.used_plans: list[Plan] = []
        self.forgotten: list[tuple[str, str, str, str]] = []

    def lookup(self, request: str, place: str, lang: str, app: str = "") -> Plan | None:
        return self.plan

    def learn(self, request: str, place: str, lang: str, actions: list[dict], start_url: str | None,
              end_url: str | None, app: str = "") -> Plan:
        self.learned.append({"request": request, "place": place, "lang": lang,
                             "lines": [entry["line"] for entry in actions],
                             "start_url": start_url, "end_url": end_url, "app": app})
        self.plan = Plan(request=request, place=place, lang=lang, kind="url", app=app, url=end_url or "")
        return self.plan

    def used(self, plan: Plan) -> None:
        self.used_plans.append(plan)

    def forget(self, request: str, place: str, lang: str, app: str = "") -> bool:
        self.forgotten.append((request, place, lang, app))
        return True


class ScriptedExecutor(FakeExecutor):
    def __init__(self, statuses: dict[str, str] | None = None, stop_after: tuple[str, ...] = ()) -> None:
        super().__init__(statuses=statuses)
        self.stop_after = set(stop_after)

    def run(self, action, snap, lang, wait: bool = True) -> Result:
        result = super().run(action, snap, lang, wait)
        if action.line() in self.stop_after:
            self.stop.set()
        return result


class UrlChangingCloud(FinishedCloud):
    def __init__(self, actions: list[dict], reader: BrowserReader, end_url: str) -> None:
        super().__init__(actions)
        self.browser = reader
        self.end_url = end_url

    def handle(self, *arguments, **keywords):
        report = super().handle(*arguments, **keywords)
        self.browser.url = self.end_url
        return report


def profile_step() -> list[tuple[int, str, str, None, str]]:
    return [(0, "other", BRAIN, None, TEXT)]


def make_live(reader: BrowserReader, *, cloud=None, plans: FakePlans | None = None,
              executor: FakeExecutor | None = None) -> tuple[LiveCommand, FakeSession, FakeExecutor]:
    session = FakeSession([])
    session.reader = reader
    executor = executor or FakeExecutor()
    router = RememberingRouter({TEXT: profile_step()})
    command = LiveCommand(session, executor, router=router, log=lambda *_: None, cloud=cloud, plans=plans,
                          decide=lambda note: None, forget=lambda: 0,
                          vault_factory=lambda: Vault(profile_data={}))
    return command, session, executor


def profile_plan(kind: str = "url", lines: tuple[str, ...] = ()) -> Plan:
    return Plan(request=TEXT, place="github.com", lang="en", kind=kind, app=APP,
                url=END_URL if kind == "url" else "", lines=lines)


def test_stop_during_url_wait_does_not_learn_a_plan() -> None:
    reader = BrowserReader(START_URL)
    plans = FakePlans()
    command, _session, executor = make_live(reader, cloud=FinishedCloud([action("press #7")]), plans=plans)

    def stop_while_loading() -> None:
        executor.stop.set()
        reader.url = END_URL

    reader.on_pump = stop_while_loading
    command.finish(TEXT, "en")

    assert executor.stop.is_set()
    assert plans.learned == []
    assert command.brain_reports[-1].stopped is True
    command.close()


def test_stopped_action_without_stop_flag_does_not_learn_a_plan() -> None:
    reader = BrowserReader(START_URL)
    plans = FakePlans()
    command, _session, executor = make_live(reader, cloud=FinishedCloud([action("press #7", STOPPED)]), plans=plans)

    command.finish(TEXT, "en")

    assert not executor.stop.is_set()
    assert plans.learned == []
    assert command.brain_reports[-1].stopped is True
    command.close()


def test_a_finished_plan_is_still_learned_after_the_page_changes() -> None:
    reader = BrowserReader(START_URL)
    plans = FakePlans()
    cloud = UrlChangingCloud([action("press #7")], reader, END_URL)
    command, _session, _executor = make_live(reader, cloud=cloud, plans=plans)

    command.finish(TEXT, "en")

    assert plans.learned == [{"request": TEXT, "place": "github.com", "lang": "en",
                              "lines": ["press #7"], "start_url": START_URL, "end_url": END_URL, "app": APP}]
    assert command.brain_reports[-1].stopped is False
    command.close()


def test_stop_during_the_last_replayed_action_does_not_use_the_plan() -> None:
    plan = profile_plan()
    plans = FakePlans(plan)
    reader = BrowserReader(START_URL)
    executor = ScriptedExecutor(stop_after=(REPLAY_LINE,))
    command, _session, _executor = make_live(reader, plans=plans, executor=executor)

    command.finish(TEXT, "en")

    assert executor.stop.is_set()
    assert executor.ran == [REPLAY_LINE]
    assert plans.used_plans == [] and plans.forgotten == []
    assert command.brain_reports[-1].stopped is True
    assert command.brain_reports[-1].finished is False
    command.close()


def test_a_stopped_replayed_action_is_not_forgotten_or_sent_to_the_cloud() -> None:
    plan = profile_plan()
    plans = FakePlans(plan)
    reader = BrowserReader(START_URL)
    executor = ScriptedExecutor(statuses={REPLAY_LINE: STOPPED})
    cloud = FinishedCloud([])
    command, session, _executor = make_live(reader, cloud=cloud, plans=plans, executor=executor)

    command.finish(TEXT, "en")

    assert not executor.stop.is_set()
    assert executor.ran == [REPLAY_LINE]
    assert plans.used_plans == [] and plans.forgotten == []
    assert session.calls == [] and cloud.calls == []
    assert command.brain_reports[-1].stopped is True
    command.close()


def test_stop_during_a_replay_pause_marks_the_report_stopped() -> None:
    lines = ('open_url "https://github.com/"', "key cmd+l")
    plan = profile_plan(kind="lines", lines=lines)
    plans = FakePlans(plan)
    reader = BrowserReader(START_URL)
    executor = FakeExecutor()
    command, _session, _executor = make_live(reader, plans=plans, executor=executor)
    reader.on_pump = executor.stop.set

    command.finish(TEXT, "en")

    assert executor.stop.is_set()
    assert executor.ran == [lines[0]]
    assert plans.used_plans == [] and plans.forgotten == []
    assert command.brain_reports[-1].stopped is True
    assert command.brain_reports[-1].finished is False
    command.close()


def test_a_successful_replay_still_uses_the_plan() -> None:
    plan = profile_plan()
    plans = FakePlans(plan)
    reader = BrowserReader(START_URL)
    executor = FakeExecutor()
    command, session, _executor = make_live(reader, plans=plans, executor=executor)

    report = command.finish(TEXT, "en")

    assert executor.ran == [REPLAY_LINE]
    assert plans.used_plans == [plan] and plans.forgotten == []
    assert session.calls == []
    assert command.brain_reports[-1].finished is True
    assert command.brain_reports[-1].stopped is False
    assert [entry["detail"] for entry in report.actions] == ["remembered"]
    command.close()


def test_a_failed_first_replayed_step_is_still_forgotten_and_planned_again() -> None:
    plan = profile_plan()
    plans = FakePlans(plan)
    reader = BrowserReader(START_URL)
    executor = ScriptedExecutor(statuses={REPLAY_LINE: FAILED})
    cloud = FinishedCloud([])
    command, session, _executor = make_live(reader, cloud=cloud, plans=plans, executor=executor)

    command.finish(TEXT, "en")

    assert plans.forgotten == [(plan.request, plan.place, plan.lang, plan.app)]
    assert plans.used_plans == []
    assert session.calls == [(TEXT, [])]
    assert len(cloud.calls) == 1
    command.close()


def test_a_refused_replayed_step_is_still_forgotten_without_falling_back() -> None:
    plan = profile_plan()
    plans = FakePlans(plan)
    reader = BrowserReader(START_URL)
    executor = ScriptedExecutor(statuses={REPLAY_LINE: REFUSED})
    cloud = FinishedCloud([])
    command, session, _executor = make_live(reader, cloud=cloud, plans=plans, executor=executor)

    report = command.finish(TEXT, "en")

    assert plans.forgotten == [(plan.request, plan.place, plan.lang, plan.app)]
    assert plans.used_plans == []
    assert session.calls == [] and cloud.calls == []
    assert "a remembered step did not happen" in report.error
    command.close()
