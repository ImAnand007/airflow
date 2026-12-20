from __future__ import annotations

from runtime.realtime.runner import ECHO_MARGIN_RATIO, is_talking_over

QUIET = 0.001
REPLY = 0.2


def test_energy_over_the_reply_is_the_user_talking_over_it() -> None:
    assert is_talking_over(REPLY * ECHO_MARGIN_RATIO + QUIET, REPLY)


def test_the_reply_coming_back_into_the_microphone_is_not_the_user() -> None:
    assert not is_talking_over(REPLY, REPLY)


def test_nothing_is_the_user_while_the_reply_is_inaudible() -> None:
    assert not is_talking_over(1.0, 0.0)


def test_a_loud_room_does_not_talk_over_a_reply_that_is_not_playing() -> None:
    assert not is_talking_over(1.0, 0.005)
