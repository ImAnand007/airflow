from __future__ import annotations

from runtime.aiming.trigger import KEYS_THAT_MAY_LET_GO, Trigger


def _after(*sent: tuple[str, bool]) -> str:
    trigger = Trigger()
    for key, is_still_held in sent:
        trigger.was_sent(key)
        trigger.came_to(is_still_held=is_still_held)

    return trigger.key


def test_a_key_that_let_nothing_go_is_followed_by_the_next_one() -> None:
    first, second, third, _ = KEYS_THAT_MAY_LET_GO

    assert _after() == first
    assert _after((second, True)) == first
    assert _after((first, True), (second, True)) == third


def test_the_key_that_worked_stays_although_it_came_too_soon_once() -> None:
    assert _after(("space", True), ("enter", False), ("enter", True)) == "enter"


def test_a_key_that_turns_it_and_a_turn_with_no_key_say_nothing() -> None:
    assert _after(("left", True), ("right", False)) == KEYS_THAT_MAY_LET_GO[0]
