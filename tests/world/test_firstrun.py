from __future__ import annotations

from pathlib import Path

import pytest

from runtime.result import FAILED, Result
from runtime.world import layers, store
from runtime.world.schema import Outcome
from tests.world.desk import Desk, ask
from tests.world.mac import FINDER, NOTES, Mac, perform, screen
from tests.world.shipping import LABELLED, ship
from tests.world.test_forget import told

NAME = "create folder"
PLANNED = ["press #1", 'type #2 "Trips"\npress #3', "done"]


@pytest.fixture(autouse=True)
def base(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ship(monkeypatch, tmp_path, LABELLED)


def ran(mac: Mac, value: str = "Trips") -> Outcome:
    known = layers.load()

    return perform(mac, f'run "{NAME}" "{value}"', *known.skills.values())


@pytest.mark.parametrize("cloud", [True, False])
def test_a_first_task_runs_a_shipped_skill_with_no_planner_and_counts_its_win(cloud: bool) -> None:
    report, desk, planner = ask("Make a folder called Trips in Notes", [], cloud=cloud)

    assert report.finished and desk.rows == ["Trips"] and planner.requests == []
    assert (store.load().skills[NAME].wins, store.load().taken) == (1, (NAME,))


def test_a_shipped_skill_whose_control_has_another_name_falls_to_the_planner_and_is_repaired() -> None:
    unlike = Desk()
    unlike.renamed_button = "Compose"

    report, desk, planner = ask("make a folder called Trips in Notes", PLANNED, desk=unlike)

    assert report.finished and desk.rows == ["Trips"] and planner.requests
    assert store.load().skills[NAME].steps[0].line() == 'press button "Compose"'
    assert list(layers.load().skills) == [NAME]


def test_a_shipped_skill_that_keeps_failing_is_not_tried_a_third_time() -> None:
    unlike = Desk()
    unlike.renamed_button = "Compose"
    for _ in range(2):
        report, _, _ = ask("make a folder called Trips in Notes", [], desk=unlike)
        assert not report.finished
    unlike.ran.clear()

    ask("make a folder called Trips in Notes", [], desk=unlike)

    assert store.load().skills[NAME].losses == 2 and unlike.ran == []


def test_saying_that_a_shipped_skill_was_wrong_marks_it_and_takes_its_request_away() -> None:
    (course,) = told("make a folder called Trips in Notes", [])

    course.forget()

    skill = store.load().skills[NAME]
    assert (skill.wins, skill.losses) == (0, 1)
    assert [request.lang for request in layers.load().requests] == ["es"]


def test_a_control_that_is_not_there_costs_about_a_second_and_nothing_is_sent() -> None:
    mac = Mac(screen('button "Compose"', app=NOTES))

    outcome = ran(mac)

    assert not outcome.result.ok and outcome.is_at_fault
    assert mac.ran == [] and mac.now < 1.5


def test_an_app_that_is_not_installed_costs_one_line_and_says_nothing_about_the_skill() -> None:
    mac = Mac(screen('button "Share"', app=FINDER))
    mac.answers['open_app "Notes"'] = [Result(FAILED, 'open_app "Notes"', "no app has this name")]

    outcome = ran(mac)

    assert not outcome.result.ok and not outcome.is_at_fault
    assert mac.ran == [] and mac.now < 0.1


def test_a_risk_that_the_screen_shows_stops_a_shipped_skill_before_the_step(
        tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> None:
    risky = LABELLED.replace('- press button "New folder"', '- press button "{name}"')
    ship(monkeypatch, tmp_path_factory.mktemp("risky"), risky)
    mac = Mac(screen('button "Delete"', app=NOTES))

    outcome = ran(mac, "Delete")

    assert outcome.result.risk == "delete" and mac.ran == []
