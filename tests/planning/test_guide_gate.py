from __future__ import annotations

import pytest

from runtime.actions import parse_line
from runtime.fast import BRAIN
from runtime.guide import gate
from runtime.live import LiveCommand
from runtime.session import Report
from tests.support.live_fakes import FakeExecutor, FakeReader, FakeRouter

ASKED = "how do I change the wallpaper"
TABLE = {ASKED: [(0, "other", BRAIN, None, ASKED)]}


@pytest.fixture(autouse=True)
def clean_preferences():
    from runtime import preferences
    preferences.reset()
    yield
    preferences.reset()


class RunningSession:
    """A planner whose lines are run through the executor it was given."""

    def __init__(self, executor, lines: list[str]) -> None:
        self.reader, self.brain, self.ex, self.lines = FakeReader(), object(), executor, lines

    def handle(self, transcript, lang, t0=None, history=None, first_snap=None, forbid=(), look=False,
               permit=None, max_rounds=None, first_plan=None, sight=False, first_picture=None) -> Report:
        rep = Report(lang=lang, transcript=transcript)
        for line in self.lines:
            res = self.ex.run(parse_line(line), first_snap, lang)
            rep.actions.append({"line": res.action, "status": res.status, "detail": res.detail,
                                "fallback": res.fallback, "risk": res.risk, "ms": res.ms, "t": 0.0})
        rep.finished = True
        return rep


def make_guide(lines: list[str]):
    raw = FakeExecutor()
    gated = gate.wrap(raw)
    session = RunningSession(gated, lines)
    lc = LiveCommand(session, gated, router=FakeRouter(TABLE), log=lambda *_: None, decide=lambda note: None)
    return lc, raw


def test_a_press_from_the_planner_is_refused_and_a_draw_plus_answer_run() -> None:
    lines = ["press #1", 'draw circle #2 "Settings"', 'answer "Open the menu"']
    lc, raw = make_guide(lines)

    lc.finish(ASKED, "en")

    assert raw.ran == ['draw circle #2 "Settings"', 'answer "Open the menu"']


def test_the_refusal_tells_the_planner_what_to_do_instead() -> None:
    lc, _ = make_guide(["press #1", 'answer "point at the menu"'])

    report = lc.finish(ASKED, "en")

    detail = report.actions[0]["detail"]
    assert "press" in detail and "point" in detail


def test_an_acting_line_runs_when_the_request_is_not_a_guide_request() -> None:
    table = {"open notes": [(0, "other", BRAIN, None, "open notes")]}
    raw = FakeExecutor()
    gated = gate.wrap(raw)
    session = RunningSession(gated, ["press #1"])
    lc = LiveCommand(session, gated, router=FakeRouter(table), log=lambda *_: None, decide=lambda note: None)

    lc.finish("open notes", "en")

    assert raw.ran == ["press #1"]


class Planner:
    sees_content = True
    cloud = True

    def __init__(self) -> None:
        self.systems: list[str | None] = []

    def plan(self, lang, transcript, snap, history, notes=None, conversation=None, picture=None, system=None):
        self.systems.append(system)
        return iter(())


def test_the_planner_is_given_the_guide_prompt_while_guide_mode_is_on() -> None:
    planner, active = Planner(), [False]
    brain = gate.wrap_brain(planner, lambda: active[0])

    list(brain.plan("en", ASKED, None, []))
    active[0] = True
    list(brain.plan("en", ASKED, None, []))

    assert planner.systems[0] is None
    assert planner.systems[1] == gate.prompt()


def test_a_planner_with_no_system_message_is_left_alone() -> None:
    class Selector:
        def plan(self, lang, transcript, snap, history):
            return iter(())

    selector = Selector()

    assert gate.wrap_brain(selector, lambda: True) is selector
