from __future__ import annotations

from runtime.aiming.trigger import KEYS_THAT_MAY_LET_GO, Trigger

FIRST, SECOND, THIRD, LAST = KEYS_THAT_MAY_LET_GO


def _after(*sent: tuple[str, bool]) -> str:
    trigger = Trigger()
    for key, is_still_held in sent:
        trigger.was_sent(key)
        trigger.came_to(is_still_held=is_still_held)

    return trigger.key


def test_a_key_that_let_nothing_go_is_followed_by_the_next_one() -> None:
    assert _after() == FIRST
    assert _after((SECOND, True)) == FIRST
    assert _after((FIRST, True), (SECOND, True)) == THIRD


def test_a_key_after_which_it_went_stays_until_it_does_nothing() -> None:
    assert _after((SECOND, False), (SECOND, False)) == SECOND
    assert _after((SECOND, False), (SECOND, True)) == FIRST
    assert _after((SECOND, True), (FIRST, False), (SECOND, True)) == FIRST


def test_once_all_were_tried_the_one_after_which_it_went_most_often_stays() -> None:
    tried = ((SECOND, False), (SECOND, True), (FIRST, False), (FIRST, False), (FIRST, True), (THIRD, True), (LAST, True))

    assert _after(*tried) == FIRST


def test_a_key_that_turns_it_and_a_turn_with_no_key_say_nothing() -> None:
    assert _after(("left", True), ("right", False)) == FIRST
