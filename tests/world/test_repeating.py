from __future__ import annotations

from itertools import count

import pytest

from runtime.recall.access import untrusted
from runtime.session_types import Report
from runtime.world import store

from .test_session import Desk, DeskSession, Planner, ask, world_file as world_file

FIRST = ['open_app "Notes"', "press #1", 'type #2 "Taxes"\npress #3']
REST = 'again "Taxes" "Trips"\nagain "Taxes" "Work"\ndone'
REQUEST = "folders for Taxes, Trips and Work in Notes"


def test_the_rest_of_a_list_is_one_planner_turn() -> None:
    report, desk, planner = ask(REQUEST, [*FIRST, REST])

    assert report.finished and desk.rows == ["Taxes", "Trips", "Work"]
    assert desk.ran.count('open_app "Notes"') == 1
    assert planner.requests[-1][2].startswith("You name skills") and len(planner.requests) == len(FIRST) + 2


def test_a_list_teaches_its_item_and_not_its_words() -> None:
    ask(REQUEST, [*FIRST, REST])

    (skill,) = store.load().skills.values()

    assert (len(skill.steps), skill.parameters, store.load().requests) == (3, ("name",), ())


@pytest.mark.parametrize("is_live", [True, False])
def test_an_item_is_repeated_where_nothing_may_be_learned(monkeypatch: pytest.MonkeyPatch, is_live: bool) -> None:
    desk, planner = Desk(), Planner([*FIRST, REST])
    if is_live:
        with untrusted():
            report = DeskSession(desk, planner).handle(REQUEST, "en")
    else:
        monkeypatch.setenv("FREEFALL_WORLD", "0")
        report = DeskSession(desk, planner).handle(REQUEST, "en")

    assert report.finished and desk.rows == ["Taxes", "Trips", "Work"]
    monkeypatch.setenv("FREEFALL_WORLD", "1")
    assert store.load().skills == {}


class ChangingDesk(Desk):
    """The button that confirms has another name after the first folder."""

    def run(self, *given, **named):
        done = super().run(*given, **named)
        self.confirm = "Create" if self.rows else "OK"
        return done


class QuickSession(DeskSession):
    monotonic = staticmethod(count(0.0, 0.1).__next__)


def told(replies: list[str], **options: bool) -> tuple[Report, Desk, list[str]]:
    seen: list[str] = []

    class Listening(Planner):
        def plan(self, lang, transcript, snap, history, *given, **named):
            seen[:] = history
            return super().plan(lang, transcript, snap, history, *given, **named)

    desk = ChangingDesk()
    return QuickSession(desk, Listening(replies)).handle(REQUEST, "en", **options), desk, seen


def test_a_difference_stops_the_list_and_the_planner_goes_on_knowing_why() -> None:
    report, desk, history = told([*FIRST, REST, "press #3", "done"])

    assert report.finished and desk.rows == ["Taxes", "Trips"]
    (failure,) = [line for line in history if "failed" in line]
    assert failure.startswith('again "Taxes" "Trips"')
    assert 'step 3 of 3, press button "OK": its control is not on the screen' in failure


def test_a_task_that_does_not_follow_its_steps_says_so() -> None:
    _, desk, history = told(['again "Taxes" "Trips"', "done"], look=True)

    assert desk.ran == [] and "cannot run in this task" in history[-1]
