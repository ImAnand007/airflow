from __future__ import annotations

import pytest

from tests.support.longtask_fakes import BoardSession, Planner, Selector

DIRECTIONS = ("up", "down", "top", "bottom")


@pytest.mark.parametrize("first", DIRECTIONS)
@pytest.mark.parametrize("second", DIRECTIONS)
def test_cloud_directional_scroll_lets_the_planner_observe_before_the_next_scroll(
        first: str, second: str) -> None:
    planner = Planner([f"scroll {first}\nscroll {second}\ndone"])
    session = BoardSession(planner)

    report = session.handle("find the section", "en")

    assert report.finished
    assert session.ex.ran == [f"scroll {first}"]
    assert len(planner.turns) == 2


def test_the_next_cloud_planner_turn_sees_the_scroll_that_already_ran() -> None:
    planner = Planner(["scroll down\nscroll down\ndone", "scroll down\ndone"])
    session = BoardSession(planner)

    report = session.handle("find the section", "en")

    assert report.finished
    assert session.ex.ran == ["scroll down", "scroll down"]
    assert len(planner.turns) == 2
    assert any(line.startswith("scroll down") for line in planner.turns[1]["history"])


def test_a_scroll_followed_by_done_still_terminates_in_the_same_plan() -> None:
    planner = Planner(["scroll down\ndone"])
    session = BoardSession(planner)

    report = session.handle("find the section", "en")

    assert report.finished
    assert session.ex.ran == ["scroll down"]
    assert len(planner.turns) == 1


def test_local_explicit_repeated_scrolls_still_run_both_planned_lines() -> None:
    session = BoardSession(Selector("scroll down\nscroll down\ndone"))

    report = session.handle("scroll down twice", "en")

    assert report.finished
    assert session.ex.ran == ["scroll down", "scroll down"]


def test_a_targeted_scroll_still_chains_the_next_scroll_line() -> None:
    planner = Planner(["scroll #1\nscroll down\ndone"])
    session = BoardSession(planner)

    report = session.handle("bring it into view", "en")

    assert report.finished
    assert session.ex.ran == ["scroll #1", "scroll down"]
    assert len(planner.turns) == 1
