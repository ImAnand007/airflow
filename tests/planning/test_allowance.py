import pytest

from runtime.longtask import AutomaticTurns, COST_LIMIT
from tests.planning.test_longtask import BoardSession, Planner


@pytest.mark.parametrize("limit", [0, 1, 3])
def test_a_planner_cannot_raise_a_callers_limit(limit: int) -> None:
    session = BoardSession(Planner(["long\npress #1"] * 5))

    report = session.handle("Try the controls", "en", max_rounds=limit)

    assert len(session.ex.ran) == limit
    assert len(session.brain.turns) == limit
    assert not report.finished


@pytest.mark.parametrize("language", ["es", "en"])
def test_observable_progress_can_earn_the_next_turn_without_a_long_directive(language: str) -> None:
    session = BoardSession(Planner(["press #1"] * 20 + ["done"]))

    report = session.handle("Control", language, max_rounds=AutomaticTurns(16))

    assert report.finished and len(session.ex.ran) == 20
    assert len(session.brain.turns) == 21


def test_an_unchanged_screen_earns_no_extra_turns() -> None:
    session = BoardSession(Planner(["press #1", "press #2"]))
    session.advancing = False

    report = session.handle("Control", "en", max_rounds=AutomaticTurns(1))

    assert not report.finished
    assert session.ex.ran == ["press #1"]


def test_automatic_extension_respects_the_configured_ceiling() -> None:
    session = BoardSession(Planner(["press #1"] * 45))

    report = session.handle("Control", "en", max_rounds=AutomaticTurns(2))

    assert not report.finished
    assert len(session.ex.ran) == 40


def test_the_cost_ceiling_survives_automatic_extension() -> None:
    session = BoardSession(Planner(["press #1"] * 8, cost=0.2))

    report = session.handle("Control", "en", max_rounds=AutomaticTurns(1))

    assert report.error == COST_LIMIT.format(dollars=0.5)
    assert len(session.brain.turns) == 3
