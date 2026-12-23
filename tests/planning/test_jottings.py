from __future__ import annotations

from runtime.actions import Action, parse
from runtime.briefing import Briefing
from runtime.jottings import HOW, LEAD, MOST_JOTTINGS, Jottings, hint
from runtime.request import user_message
from runtime.snapshot import Snapshot
from tests.support.longtask_fakes import BoardSession, Planner

SCREEN = Snapshot(app={"name": "Board", "pid": 3}, window="Board", texts=["Left window: open"])


def test_what_is_written_down_is_no_action_and_comes_back_once_the_latest_last() -> None:
    jottings = Jottings()
    ran = list(jottings.lines(parse('remember "left is open"\npress #1\nremember "right is  shut"\nremember "left is open"')))

    assert ran == [Action("press", target=1, raw="press #1", position=ran[0].position)]
    assert jottings.notes() == [f"{LEAD}\n- right is shut\n- left is open"]


def test_only_the_latest_are_kept_and_nothing_is_told_before_the_first() -> None:
    jottings = Jottings()
    assert jottings.notes() == []

    list(jottings.lines(parse("\n".join(f'remember "fact {number}"' for number in range(MOST_JOTTINGS + 2)))))

    assert jottings.notes()[0].count("\n- ") == MOST_JOTTINGS and "fact 1\n" not in jottings.notes()[0]


def test_it_is_told_with_the_notes_of_the_turn() -> None:
    briefing = Briefing("arm it")
    list(briefing.jottings.lines(parse('remember "left is open"')))

    assert "left is open" in "\n".join(briefing.notes(SCREEN))


def test_a_planner_is_told_how_once_a_request_takes_several_steps_or_may_wait() -> None:
    assert hint([], may_wait=False) == hint(["press #1", "press #2"], may_wait=False) == ""
    assert hint([], may_wait=True) == hint(["press #1", "press #2", "press #3"], may_wait=False) == HOW
    assert HOW in user_message("en", "once the left one is open, arm it", SCREEN, [], cloud=True)
    assert HOW not in user_message("en", "arm it", SCREEN, [], cloud=True)


def test_the_next_turn_of_a_task_is_told_what_the_one_before_wrote_down() -> None:
    planner = Planner(['remember "left is open"\npress #1', "done"])
    session = BoardSession(planner)

    session.handle("arm it", "en")

    assert not any(line.startswith("remember") for line in planner.turns[1]["history"])
    assert "left is open" in "\n".join(planner.turns[1]["notes"])
