from __future__ import annotations

from dataclasses import dataclass

from runtime.actions import parse_line
from runtime.result import DONE, STALE, STOPPED, TIMED, Result
from runtime.world.record import Trace
from tests.moving.worlds import page
from tests.support.keyfakes import Keyboard, LiveReader


@dataclass
class Moment:
    is_same: bool = True
    goes_on: bool = True
    unmet: str = ""

    def is_same_window(self) -> bool:
        return self.is_same

    def arrive(self) -> bool:
        return self.goes_on


class Hands(Keyboard):
    def __init__(self) -> None:
        super().__init__(LiveReader())
        self.clicks: list[tuple[float, float, int]] = []

    def _click(self, x: float, y: float, count: int = 1, button: str = "left", settle_s: float = 0.0) -> bool:
        self.clicks.append((x, y, count))
        return True


def test_a_key_of_a_series_is_sent_with_nothing_read() -> None:
    hands = Hands()
    hands.reader.ax = None

    result = hands.run(parse_line("key down"), page(), "en", moment=Moment())

    assert (result.status, result.fallback, hands.pressed) == (DONE, TIMED, ["down"])


def test_a_key_of_a_series_is_sent_as_many_times_as_it_says() -> None:
    hands = Hands()
    hands.reader.pump = lambda seconds: None

    result = hands.run(parse_line("key left x3"), page(), "en", moment=Moment())

    assert (result.status, result.action, hands.pressed) == (DONE, "key left x3", ["left"] * 3)


def test_a_click_of_a_series_lands_on_the_point_of_the_picture() -> None:
    hands = Hands()
    hands.point_origin = [0.0, 100.0, 1324.0, 768.0]

    result = hands.run(parse_line("open #1 200 300"), page(), "en", moment=Moment())

    assert result.status == DONE and hands.clicks == [(200.0, 400.0, 2)]


def test_nothing_is_sent_to_another_window() -> None:
    hands = Hands()

    result = hands.run(parse_line("key down"), page(), "en", moment=Moment(is_same=False))

    assert result.status == STALE and hands.pressed == []


def test_nothing_is_sent_after_a_stop() -> None:
    hands = Hands()

    result = hands.run(parse_line("key down"), page(), "en", moment=Moment(goes_on=False))

    assert result.status == STOPPED and hands.pressed == []


def test_nothing_is_sent_when_what_a_line_waits_for_does_not_come() -> None:
    hands = Hands()

    result = hands.run(parse_line("key down"), page(), "en", moment=Moment(goes_on=False, unmet="nothing changed there"))

    assert (result.status, result.detail) == (STALE, "nothing changed there") and hands.pressed == []


def test_a_timed_line_is_never_learned_as_a_step_of_its_own() -> None:
    trace = Trace()

    trace.step(parse_line("key down"), page(), Result(DONE, "key down", fallback=TIMED))

    assert trace.steps == [None]
