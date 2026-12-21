from __future__ import annotations

from runtime.taskends import DEFAULT_UNFINISHED
from tests.support.longtask_fakes import BoardSession, Planner


def test_a_task_that_ends_with_an_error_is_closed_with_the_planners_own_words() -> None:
    planner = Planner(["long\npress #1"] + ["press #1"] * 2 + ['answer "I stopped: nothing changed."'])
    session = BoardSession(planner)
    session.advancing = False

    report = session.handle("play a game", "en")

    assert report.error and report.answer == "I stopped: nothing changed."


def test_a_task_that_ends_with_an_error_falls_back_to_the_localized_reason() -> None:
    planner = Planner(["long\npress #1"] + ["press #1"] * 4)
    session = BoardSession(planner)
    session.advancing = False

    report = session.handle("play a game", "en")

    assert report.error and report.answer == DEFAULT_UNFINISHED


def test_the_localized_reason_uses_the_language_of_the_request() -> None:
    planner = Planner(["long\npress #1"] + ["press #1"] * 4)
    session = BoardSession(planner)
    session.advancing = False

    report = session.handle("jugá un juego", "es")

    assert report.answer == "No pude terminar la tarea."


def test_action_lines_in_the_closing_reply_are_not_run() -> None:
    planner = Planner(["long\npress #1"] + ["press #1"] * 3 + ["press #2"])
    session = BoardSession(planner)
    session.advancing = False

    report = session.handle("play a game", "en")

    assert report.answer == DEFAULT_UNFINISHED
    assert session.ex.ran == ["press #1"] * 3


def test_a_task_that_already_told_the_user_something_is_not_closed_again() -> None:
    planner = Planner(['long\nanswer "There is nothing to do."', "press #1"] + ["press #1"] * 4)
    session = BoardSession(planner)
    session.advancing = False

    report = session.handle("play a game", "en")

    assert report.answer == "There is nothing to do."
