from __future__ import annotations

from runtime import afterthought
from runtime.moving import telling
from runtime.progress.messages import NO_EFFECT
from tests.moving.fakes import picture_of, scene
from tests.moving.worlds import page

STILL = [picture_of(scene(), 1.0).note()]
MOVING = [telling.told(picture_of(scene(), 1.0), [], 2.0).note()]
STEERED = ["key down", "wait 1.4", "key left", "look   -> a picture is attached to this turn"]


def test_what_moves_does_not_wait_for_a_thought() -> None:
    assert afterthought.is_called_for(STEERED, STILL, page())
    assert not afterthought.is_called_for(STEERED, MOVING, page())


def test_an_activity_thinks_only_where_the_window_waits_for_it() -> None:
    assert afterthought.is_called_for([], STILL, page(), is_chosen=True)
    assert not afterthought.is_called_for([], MOVING, page(), is_chosen=True)


def test_a_step_that_came_to_nothing_is_thought_about_even_beside_what_moves() -> None:
    history = ["press #12   -> done, but nothing on screen changed", NO_EFFECT]

    assert afterthought.is_called_for(history, MOVING, page())
