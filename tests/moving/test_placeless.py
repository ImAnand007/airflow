from __future__ import annotations

import pytest

from runtime.actions import parse
from runtime.moving import placeless
from runtime.otherside import SLICE_SECONDS
from tests.support.longtask_fakes import Snapshot
from tests.support.watch_fakes import LIMITS, TimedPlanner, WatchedPage

AS_NEWS = 'wait "a change at 350 480 of the picture"'


def _lines(reply: str, *, is_quiet: bool = True) -> list[str]:
    return [action.line() for action in placeless.lines(iter(parse(reply)), lambda: is_quiet)]


@pytest.mark.parametrize("reply", ["wait #1 350 480", "wait #1 350 480\nlook", "wait #1 350 480\nread"])
def test_a_wait_for_a_place_with_nothing_to_do_under_it_is_one_for_news(reply: str) -> None:
    assert _lines(reply) == [AS_NEWS]
    assert _lines(reply, is_quiet=False) == reply.split("\n")


@pytest.mark.parametrize("reply", [
    "wait #1 350 480\nkey space\nlook", 'wait #1 350 480\npress button "Take"', "wait 1.5\nlook",
    'wait words "parcel" "delivered"', 'wait gone "Loading"\nlook',
    "press #2\nlook", "wait #1 350 480\nkey down\nwait #1 200 100\nkey left",
])
def test_a_wait_that_holds_a_step_goes_on_waiting_for_its_place(reply: str) -> None:
    assert _lines(reply) == reply.split("\n")


def test_news_in_another_part_of_the_screen_end_a_wait_for_a_place_with_nothing_under_it() -> None:
    def shown(now: float, ran: list[str]) -> str:
        return "Paged" if ran else "Samir declined" if now >= 60.0 else "Pending"

    def reply(snapshot: Snapshot, turn: int) -> str:
        return "done" if "Paged" in snapshot.texts else "press #1" if "Samir declined" in snapshot.texts else "wait #2 5 5\nlook"

    page = WatchedPage(TimedPlanner(reply), shown)

    report = page.ask("If Samir declines, page the backup")

    assert report.finished and page.ex.ran == ["press #1"]
    assert min(asked for asked in page.brain.asked_at if asked >= 60.0) - 60.0 < 1.0


def test_a_wait_for_a_place_with_nothing_under_it_is_a_short_one_when_the_request_waits_for_nothing() -> None:
    page = WatchedPage(TimedPlanner(lambda snapshot, turn: "press #1\ndone" if turn else "wait #2 5 5\nlook"), lambda now, ran: "Sites")

    page.ask("Book the site")

    assert page.ex.ran == ["press #1"] and sum(page.reader.pumped) <= LIMITS["wait_s"] + SLICE_SECONDS
