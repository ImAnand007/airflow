"""The real Mac's side of the background benchmark, driven through fakes of the reader and the process."""
from __future__ import annotations

import sys
from types import SimpleNamespace

from benchmark.background.host import USER_APP_MODULE, RealBackgroundAgent, RealBackgroundHost
from benchmark.background.schema import AppSighting
from runtime import lang as L
from runtime import target as command_target
from runtime.live import LiveReport
from runtime.safety import StopFlag

USER_PID = 4242
TARGET = AppSighting(41, "com.apple.TextEdit", "/System/Applications/TextEdit.app")


class FakeAS:
    def __init__(self) -> None:
        self.performed: list[tuple[object, str]] = []

    def AXUIElementPerformAction(self, element: object, action: str) -> int:
        self.performed.append((element, action))
        return 0


class FakeAX:
    def __init__(self) -> None:
        self.nodes: dict[object, dict] = {}
        self.sets: list[tuple[object, str, object]] = []
        self.AS = FakeAS()

    def app_element(self, pid: int) -> str:
        return f"app{pid}"

    def attr_raw(self, element: object, name: str) -> object:
        return self.nodes.get(element, {}).get(name)

    def attr(self, element: object, name: str) -> object:
        return self.nodes.get(element, {}).get(name)

    def set_attr(self, element: object, name: str, value: object) -> int:
        self.sets.append((element, name, value))
        return 0


class FakeReader:
    def __init__(self) -> None:
        self.ax = FakeAX()
        self.front_pid = TARGET.pid
        self.pumps = 0

    def actual_front(self) -> dict:
        if self.front_pid == TARGET.pid:
            return {"pid": TARGET.pid, "bundle_id": TARGET.bundle_id, "path": TARGET.path}
        return {"pid": self.front_pid, "bundle_id": "", "path": ""}

    def pump(self, seconds: float) -> None:
        self.pumps += 1
        if self.pumps == 3:
            self.ax.nodes[f"app{USER_PID}"] = {"AXWindows": ["user window"], "AXFocusedWindow": "user window"}
        if ("app4242", "AXFrontmost", True) in self.ax.sets:
            self.front_pid = USER_PID


class FakeInnerHost:
    def __init__(self) -> None:
        self.ctx = {"reader": FakeReader()}
        self.sandbox = "/tmp/background-sandbox"
        self.calls: list[str] = []

    def state(self) -> dict:
        self.calls.append("state")
        return {"front_app": "the app in front", "labels": ["what the user is writing"]}

    def tidy(self) -> None:
        self.calls.append("tidy")

    def close(self) -> None:
        self.calls.append("close")


class FakeProcess:
    def __init__(self, argv: list[str], cwd: str) -> None:
        self.argv, self.cwd, self.pid = argv, cwd, USER_PID
        self.terminated = False

    def poll(self) -> int | None:
        return 0 if self.terminated else None

    def terminate(self) -> None:
        self.terminated = True

    def wait(self, timeout: float | None = None) -> int:
        return 0

    def kill(self) -> None:
        self.terminated = True


def host_with_launcher() -> tuple[RealBackgroundHost, FakeInnerHost, list[FakeProcess]]:
    inner, launched = FakeInnerHost(), []

    def launch(argv: list[str], cwd: str) -> FakeProcess:
        launched.append(FakeProcess(argv, cwd))
        return launched[-1]

    return RealBackgroundHost(inner, launch=launch), inner, launched


def test_the_user_app_is_the_benchmarks_own_process_brought_to_the_front():
    host, inner, launched = host_with_launcher()

    user = host.show_user_app()

    assert user == AppSighting(USER_PID, "")
    assert launched[0].argv == [sys.executable, "-m", USER_APP_MODULE] and launched[0].cwd == L.ROOT
    assert (f"app{USER_PID}", "AXFrontmost", True) in inner.ctx["reader"].ax.sets


def test_tidying_quits_the_user_app_before_the_ordinary_tidy():
    host, inner, launched = host_with_launcher()
    host.show_user_app()

    host.tidy()

    assert launched[0].terminated and inner.calls == ["tidy"]


def test_what_reached_the_users_window_is_read_from_its_text_area():
    host, inner, _ = host_with_launcher()
    host.show_user_app()
    nodes = inner.ctx["reader"].ax.nodes
    nodes["user window"] = {"AXRole": "AXWindow", "AXChildren": ["scroll"]}
    nodes["scroll"] = {"AXRole": "AXScrollArea", "AXChildren": ["text"]}
    nodes["text"] = {"AXRole": "AXTextArea", "AXValue": "nota"}

    assert host.text_typed_in_user_app() == "nota"


def test_the_target_window_is_closed_with_its_close_button():
    host, inner, _ = host_with_launcher()
    nodes = inner.ctx["reader"].ax.nodes
    nodes[f"app{TARGET.pid}"] = {"AXFocusedWindow": "document"}
    nodes["document"] = {"AXRole": "AXWindow", "AXCloseButton": "close button"}

    assert host.close_target_window(TARGET) is True
    assert inner.ctx["reader"].ax.AS.performed == [("close button", "AXPress")]


def test_a_target_whose_window_cannot_be_pinned_is_never_read_from_the_app_in_front():
    host, inner, _ = host_with_launcher()

    state = host.state_of(TARGET)

    assert state["front_app"] == TARGET.bundle_id and state["labels"] == [] and inner.calls == []
    assert command_target.current() is None


def test_the_front_app_is_read_with_its_path():
    host, _, _ = host_with_launcher()

    assert host.front_app() == TARGET


class FakeLive:
    def __init__(self, report: LiveReport) -> None:
        self.report, self.calls = report, []
        self.last_site = "a site"

    def start(self) -> None:
        self.calls.append("start")

    def speech_started(self) -> None:
        self.calls.append("speech")

    def finish(self, request: str, lang: str) -> LiveReport:
        self.calls.append(f"finish {request} {lang}")
        return self.report


def test_the_agent_begins_with_the_target_in_front_and_finishes_with_the_stop_reason():
    report = LiveReport(actions=[{"line": 'type #3 "x"'}], error="its window was closed", cloud_calls=1, cost_usd=0.01)
    live, stop = FakeLive(report), StopFlag()
    stop.set()
    agent = RealBackgroundAgent({"live": live, "ex": SimpleNamespace(stop=stop)})

    agent.begin()
    answer = agent("escribí x", "es")

    assert live.calls == ["start", "speech", "finish escribí x es"] and not stop.is_set() and live.last_site is None
    assert answer["stopped_because"] == "its window was closed" and answer["error"] == ""
    assert answer["actions"] == ['type #3 "x"'] and answer["steps"] == 1 and answer["cloud_calls"] == 1


def test_an_agent_that_did_nothing_and_said_nothing_is_an_error():
    agent = RealBackgroundAgent({"live": FakeLive(LiveReport()), "ex": SimpleNamespace(stop=StopFlag())})

    assert agent("x", "en")["error"] == "nothing was done"
