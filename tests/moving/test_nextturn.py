from __future__ import annotations

import pytest

from runtime.moving import telling
from runtime.moving.limits import MOST_TURNS_ON_ONE_READ
from tests.moving.worlds import LiveSession, quiet

STEER = "key down\nlook"


def opening_seconds(session: LiveSession) -> float:
    """From the last line of the first reply to the second request."""
    _, _, ran_at = session.ex.ran[0]

    return session.brain.turns[1]["at"] - ran_at


def test_the_next_turn_opens_with_no_wait_for_stillness_where_the_window_moves() -> None:
    session = LiveSession(STEER, "done")

    session.handle("steer it to the exit", "en")

    assert opening_seconds(session) < 0.5
    assert session.front_reads == 1


def test_a_quiet_window_is_given_its_time_to_settle() -> None:
    session = LiveSession(STEER, "done", draw=quiet)

    session.handle("move it down", "en")

    assert opening_seconds(session) >= session.settle_s
    assert session.front_reads == 2


def test_the_names_of_a_window_that_moves_are_read_again_soon() -> None:
    session = LiveSession(*[STEER] * 4, "done")

    session.handle("steer it to the exit", "en")

    assert len(session.brain.turns) == 5
    assert session.front_reads == 1 + 4 // (MOST_TURNS_ON_ONE_READ + 1)


def test_a_line_with_every_check_is_followed_by_a_new_read() -> None:
    session = LiveSession("key cmd+r\nlook", "done")

    session.handle("load it again", "en")

    assert session.sent_at_once() == [False] and session.front_reads == 2


def test_the_first_reply_of_a_game_is_planned_knowing_that_the_window_moves() -> None:
    session = LiveSession(STEER, "done")
    session.handle("play the game until you win", "en")

    assert telling.is_told(session.brain.turns[0]["notes"])


@pytest.mark.parametrize(("request_text", "draw"), [("play the game until you win", quiet), ("open the settings", None)])
def test_a_quiet_window_or_a_plain_request_starts_as_always(request_text: str, draw: object) -> None:
    session = LiveSession(STEER, "done", **({"draw": draw} if draw else {}))
    session.handle(request_text, "en")

    assert not telling.is_told(session.brain.turns[0]["notes"])
