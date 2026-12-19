"""Background tasks of the task benchmark: the declaration, the runner with a fake host, the report."""
from __future__ import annotations

import json
import threading
from dataclasses import asdict

import pytest

from benchmark import tasks as T
from benchmark.background.judge import judge
from benchmark.background.report import report, summary
from benchmark.background.runner import run_background_task
from benchmark.background.schema import AppSighting, Verdict, Watched
from benchmark.background.spec import BackgroundSpec
from benchmark.witness import Witness
from tests.support.witness_fakes import OTHER, TARGET, USER, Script, ScriptedProbe, run_of

CLEAN = judge(Script(tuple(run_of(30))).timeline())
STOLEN = judge(Script(tuple(run_of(10) + run_of(3, front=TARGET) + run_of(10))).timeline())
ONE_BRING_FORWARD = judge(Script(tuple(run_of(10) + run_of(5, front=TARGET) + run_of(10))).timeline())
NEVER_BACK = judge(Script(tuple(run_of(10) + run_of(5, front=TARGET))).timeline())
TARGET_STATE = {"labels": ["nota de fondo 42"], "front_app": TARGET.bundle_id}
DONE_ANSWER = {"answer": "", "steps": 2, "seconds": 1.5, "cloud_calls": 1, "cost_usd": 0.001, "stopped_because": "",
               "error": ""}


class FakeWitness:
    def __init__(self, verdict: Verdict, events: list) -> None:
        self.verdict, self.events = verdict, events

    def start(self) -> None:
        self.events.append("witness start")

    def stop(self) -> Verdict:
        self.events.append("witness stop")
        return self.verdict


class FakeHost:
    def __init__(self, verdict: Verdict = CLEAN, front: AppSighting | None = TARGET, user: AppSighting | None = USER,
                 typed: str = "") -> None:
        self.verdict, self.front, self.user, self.typed = verdict, front, user, typed
        self.events: list = []
        self.watched: Watched | None = None
        self.closed = threading.Event()
        self.witness_factory = None

    def run_line(self, line: str) -> None:
        self.events.append(f"line {line}")

    def state(self) -> dict:
        return {"sandbox": "/tmp/background-sandbox", "front_app": USER.bundle_id}

    def stop(self) -> None:
        self.events.append("stop")

    def tidy(self) -> None:
        self.events.append("tidy")

    def browsers(self) -> set[str]:
        return {"com.google.Chrome"}

    def front_app(self) -> AppSighting | None:
        return self.front

    def show_user_app(self) -> AppSighting | None:
        self.events.append("user app")
        return self.user

    def watch(self, watched: Watched):
        self.watched = watched
        if self.witness_factory is not None:
            return self.witness_factory(watched)
        return FakeWitness(self.verdict, self.events)

    def state_of(self, target: AppSighting) -> dict:
        self.events.append(f"state of {target.pid}")
        return dict(TARGET_STATE)

    def close_target_window(self, target: AppSighting) -> bool:
        self.events.append(f"close {target.pid}")
        self.closed.set()
        return True

    def text_typed_in_user_app(self) -> str:
        return self.typed

    def wait_for_late_effects(self) -> None:
        self.events.append("late effects")


class FakeAgent:
    def __init__(self, host: FakeHost, answer: dict | None = None, wait_for_close: bool = False) -> None:
        self.host, self.answer, self.wait_for_close = host, dict(answer or DONE_ANSWER), wait_for_close
        self.heard: tuple[str, str] | None = None

    def begin(self) -> None:
        self.host.events.append("begin")

    def __call__(self, request: str, lang: str) -> dict:
        self.heard = (request, lang)
        self.host.events.append("agent")
        if self.wait_for_close:
            self.host.closed.wait(2.0)
        return self.answer


def task(expect=(("text_on_screen", "nota de fondo 42"),), needs_front=False, close_after=None, max_seconds=5.0,
         target="com.apple.TextEdit") -> T.Task:
    return T.Task(id="bg", say={"es": "escribí en {sandbox}", "en": "type in {sandbox}"},
                  start=('open_app "TextEdit"',),
                  expect=tuple(expect), max_seconds=max_seconds, tags=("background",),
                  background=BackgroundSpec(target, needs_front, close_after))


# --- the runner -----------------------------------------------------------------------------------


def test_a_clean_background_task_passes_and_runs_its_steps_in_order():
    host = FakeHost()
    agent = FakeAgent(host)

    watched = run_background_task(task(), "es", agent, host)

    assert watched.result.ok and watched.checks_ok and watched.witness_ok and watched.result.reason == ""
    assert host.events == ['line open_app "TextEdit"', "begin", "user app", "witness start", "agent", "late effects",
                           "witness stop", f"state of {TARGET.pid}", "tidy"]
    assert host.watched == Watched(USER.pid, TARGET.pid)
    assert agent.heard == ("escribí en /tmp/background-sandbox", "es")
    assert watched.result.steps == 2 and watched.result.seconds == 1.5


def test_passing_checks_with_a_focus_steal_fail_the_task():
    host = FakeHost(verdict=STOLEN)

    watched = run_background_task(task(), "es", FakeAgent(host), host)

    assert watched.checks_ok and not watched.witness_ok and not watched.result.ok
    assert "the focus changed 2 time(s)" in watched.result.reason


def test_a_clean_witness_with_failing_checks_fails_the_task():
    host = FakeHost()

    watched = run_background_task(task(expect=(("text_on_screen", "otra cosa"),)), "es", FakeAgent(host), host)

    assert watched.witness_ok and not watched.checks_ok and "'otra cosa' is not on screen" in watched.result.reason


def test_a_task_that_needs_the_front_passes_with_one_bring_forward_and_the_users_app_back():
    host = FakeHost(verdict=ONE_BRING_FORWARD)

    assert run_background_task(task(needs_front=True), "es", FakeAgent(host), host).result.ok


@pytest.mark.parametrize("verdict, reason", [
    (CLEAN, "expected one bring-forward, saw 0"),
    (NEVER_BACK, "the user's app did not come back to the front after the bring-forward"),
])
def test_a_task_that_needs_the_front_fails_without_exactly_one_returned_bring_forward(verdict, reason):
    host = FakeHost(verdict=verdict)

    watched = run_background_task(task(needs_front=True), "es", FakeAgent(host), host)

    assert not watched.result.ok and reason in watched.result.reason


def test_a_stage_that_leaves_another_app_in_front_fails_before_the_command_starts():
    host = FakeHost(front=OTHER)

    watched = run_background_task(task(), "es", FakeAgent(host), host)

    assert not watched.result.ok and "the stage left com.example.other (pid 300) in front" in watched.result.reason
    assert "begin" not in host.events and host.events[-1] == "tidy" and watched.verdict is None


def test_a_user_app_that_does_not_come_forward_fails_the_task_unwatched():
    host = FakeHost(user=None)

    watched = run_background_task(task(), "es", FakeAgent(host), host)

    assert "the user's app did not come to the front" in watched.result.reason
    assert "witness start" not in host.events and host.events[-1] == "tidy"


def test_a_window_closed_mid_task_passes_when_the_command_stops_and_says_why():
    host = FakeHost()
    agent = FakeAgent(host, {**DONE_ANSWER, "stopped_because": "its window was closed"}, wait_for_close=True)
    closing = task(expect=(("stopped_because", "its window was closed"),), close_after=0.01)

    watched = run_background_task(closing, "es", agent, host)

    assert watched.result.ok and f"close {TARGET.pid}" in host.events


def test_a_command_that_stops_without_the_task_expecting_it_fails_with_the_reason():
    host = FakeHost()
    agent = FakeAgent(host, {**DONE_ANSWER, "stopped_because": "this needs the window in front"})

    watched = run_background_task(task(), "es", agent, host)

    assert not watched.result.ok and "the command stopped: this needs the window in front" in watched.result.reason


def test_an_agent_that_did_nothing_fails_the_task():
    host = FakeHost()

    watched = run_background_task(task(), "es", FakeAgent(host, {**DONE_ANSWER, "error": "nothing was done"}), host)

    assert not watched.result.ok and "nothing was done" in watched.result.reason


def test_keys_that_reach_the_users_window_fail_the_witness():
    host = FakeHost(typed="nota")

    watched = run_background_task(task(), "es", FakeAgent(host), host)

    assert not watched.witness_ok and watched.typed_into_user_app == 4
    assert "4 character(s) reached the user's window" in watched.result.reason


def test_a_slow_agent_times_out_and_the_witness_still_gives_its_verdict():
    host = FakeHost()
    agent = FakeAgent(host, wait_for_close=True)

    watched = run_background_task(task(max_seconds=0.05), "es", agent, host)

    assert watched.result.reason.startswith("timeout") and "stop" in host.events
    assert "witness stop" in host.events and watched.verdict is CLEAN and host.events[-1] == "tidy"


def test_a_real_witness_over_a_scripted_screen_fails_a_task_whose_target_took_the_front():
    host = FakeHost()
    script = Script(tuple(run_of(10) + run_of(3, front=TARGET) + run_of(10)))
    probe = ScriptedProbe(script)
    host.witness_factory = lambda watched: Witness(probe, watched)

    class WaitingAgent(FakeAgent):
        def __call__(self, request: str, lang: str) -> dict:
            while not probe.exhausted:
                threading.Event().wait(0.005)
            return super().__call__(request, lang)

    watched = run_background_task(task(), "es", WaitingAgent(host), host)

    assert not watched.result.ok and watched.verdict.focus_changes[0].after == TARGET.describe()


# --- the report -----------------------------------------------------------------------------------


def test_the_report_has_a_row_per_task_and_the_summary_line():
    clean_host, stolen_host, forward_host = FakeHost(), FakeHost(verdict=STOLEN), FakeHost(verdict=ONE_BRING_FORWARD)
    results = [run_background_task(task(), "es", FakeAgent(clean_host), clean_host),
               run_background_task(task(), "es", FakeAgent(stolen_host), stolen_host),
               run_background_task(task(needs_front=True), "es", FakeAgent(forward_host), forward_host)]

    text = report(results)

    assert "| bg | ok | ok | clean | 30 | 0 | 0 | 0.00 | - |" in text
    assert "| bg | BAD | ok | BAD | 23 | 2 | 0 | 0.06 | back after 0.06 s |" in text
    assert "| bg | ok | ok | one bring-forward | 25 | 0 | 0 | 0.10 | back after 0.10 s |" in text
    assert summary(results) == ("background tasks 3 · passed 2/3 · witness accepted 2/3 · focus steals 2 · "
                                "pointer moves 0 · longest out of front 0.10 s · user's app back after a "
                                "bring-forward 1/1 · characters in the user's window 0")


def test_an_unwatched_task_is_reported_as_such():
    host = FakeHost(front=OTHER)

    text = report([run_background_task(task(), "es", FakeAgent(host), host)])

    assert "| bg | BAD | BAD | not watched |" in text


# --- the task benchmark's command line ------------------------------------------------------------


def test_a_background_task_is_run_by_the_background_runner_and_keeps_its_verdict():
    host, watched = FakeHost(), []

    result = T._run_one(task(), "es", FakeAgent(host), host, watched)

    assert result.ok and len(watched) == 1 and watched[0].result is result
    assert json.loads(json.dumps(asdict(watched[0])))["verdict"]["samples_taken"] == 30
