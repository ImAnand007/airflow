"""What the client is told while a check runs and while the reply guides."""
from __future__ import annotations

import pytest

from runtime.actions import parse_line
from runtime.fast import BRAIN
from runtime.guide import gate
from runtime.live import LiveCommand
from runtime.session import Report
from tests.support.live_fakes import FakeExecutor, FakeReader, FakeRouter, screen as screen

ASKED = "how do I change the wallpaper"
ACTING = "open notes"
TABLE = {ASKED: [(0, "other", BRAIN, None, ASKED)], ACTING: [(0, "other", BRAIN, None, ACTING)]}


@pytest.fixture(autouse=True)
def clean_preferences():
    from runtime import preferences
    preferences.reset()
    yield
    preferences.reset()


class RunningSession:
    """A planner that reports a judge request while it runs, and runs its lines through the executor."""

    def __init__(self, executor, lines: list[str], checks: bool = False) -> None:
        self.reader, self.brain, self.ex, self.lines, self.checks = FakeReader(), object(), executor, lines, checks

    def handle(self, transcript, lang, t0=None, history=None, first_snap=None, forbid=(), look=False,
               permit=None, max_rounds=None, first_plan=None, sight=False, first_picture=None) -> Report:
        if self.checks:
            self.on_checking(True)
        try:
            report = Report(lang=lang, transcript=transcript)
            for line in self.lines:
                result = self.ex.run(parse_line(line), first_snap, lang)
                report.actions.append({"line": result.action, "status": result.status, "detail": result.detail,
                                       "fallback": result.fallback, "risk": result.risk, "ms": result.ms, "t": 0.0})
            report.finished = True
            return report
        finally:
            if self.checks:
                self.on_checking(False)


def command(lines: list[str], checks: bool = False) -> tuple[LiveCommand, list[tuple[str, dict]]]:
    events: list[tuple[str, dict]] = []
    raw = FakeExecutor()
    gated = gate.wrap(raw)
    session = RunningSession(gated, lines, checks=checks)
    live = LiveCommand(session, gated, router=FakeRouter(TABLE), log=lambda *_: None,
                       decide=lambda note: None, on_event=lambda kind, data: events.append((kind, data)))
    return live, events


def told(events: list[tuple[str, dict]], kind: str) -> list:
    return [data.get("value") for reported, data in events if reported == kind]


def test_a_check_the_session_reports_reaches_the_listener() -> None:
    live, events = command(['answer "ok"'], checks=True)

    live.finish(ACTING, "en")

    assert told(events, "checking") == [True, False]


def test_a_how_to_question_tells_the_listener_the_reply_is_guiding() -> None:
    live, events = command(['answer "Open the menu"'])

    live.finish(ASKED, "en")

    assert told(events, "guiding") == [True]


def test_a_command_that_acts_never_tells_the_listener_it_is_guiding() -> None:
    live, events = command(["press #1"])

    live.finish(ACTING, "en")

    assert told(events, "guiding") == []
