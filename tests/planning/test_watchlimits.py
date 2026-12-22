from __future__ import annotations

from itertools import pairwise

import pytest

from runtime.longtask import COST_LIMIT
from runtime.otherside import SLICE_SECONDS
from runtime.progress.misses import MOST_DROPPED
from runtime.progress.tracker import STUCK
from runtime.result import STALE, Result
from tests.planning.test_onwatch import DECLINES_AT, REQUEST, WAITED_FOR, _is_reminded, _page, _responders
from tests.support.watch_fakes import CALL_COST, LIMITS, TURN_SECONDS, Shown, TimedPlanner, WatchedPage


def test_a_plain_wait_keeps_its_limits() -> None:
    page = _page("wait")

    report = page.ask(REQUEST)

    assert report.error and page.reader.now < DECLINES_AT and page.ex.ran == []


def test_the_cost_limit_ends_a_watch() -> None:
    page = WatchedPage(TimedPlanner(lambda snapshot, turn: WAITED_FOR), lambda now, ran: "Samir Pending")

    report = page.ask(REQUEST)

    assert report.error == COST_LIMIT.format(dollars=LIMITS["most_usd"])
    assert len(page.brain.asked_at) == round(LIMITS["most_usd"] / CALL_COST)


def test_a_stop_ends_a_watch() -> None:
    page = WatchedPage(TimedPlanner(lambda snapshot, turn: WAITED_FOR), _responders)
    pump = page.reader.pump

    def stop_after_a_while(seconds: float) -> None:
        pump(seconds)
        if page.reader.now > 20.0:
            page.ex.stop.set()

    page.reader.pump = stop_after_a_while
    report = page.ask(REQUEST)

    assert report.stopped and page.reader.now < 21.0


def test_a_request_with_a_fixed_number_of_turns_is_not_put_on_watch() -> None:
    page = _page(WAITED_FOR)

    page.handle(REQUEST, "en", max_rounds=2)

    assert page.reader.now < DECLINES_AT and len(page.brain.asked_at) == 2


@pytest.mark.parametrize("shown", [
    lambda now, ran: f"Bid 28.{int(now * 2) % 90:02d} at 9:41:{int(now) % 60:02d}",
    lambda now, ran: f"Armed in {int(500 - now)}",
])
def test_figures_that_tick_reach_the_planner_every_few_seconds_and_not_on_every_tick(shown: Shown) -> None:
    page = WatchedPage(TimedPlanner(lambda snapshot, turn: 'wait "it trades above 28.90"'), shown)

    page.ask("If it trades above 28.90, buy 100")

    waits = [later - earlier - TURN_SECONDS for earlier, later in pairwise(page.brain.asked_at)]
    assert all(LIMITS["watch_figures_s"] <= wait <= LIMITS["watch_figures_s"] + 3 * SLICE_SECONDS for wait in waits)


def test_a_done_after_an_action_of_its_own_reply_gets_no_reminder() -> None:
    page = WatchedPage(TimedPlanner(lambda snapshot, turn: 'copy "Declined"\ndone' if "Declined" in snapshot.texts[0]
                                    else WAITED_FOR), _responders)

    report = page.ask("If Samir declines the request, copy the word")

    assert report.finished and page.ex.ran == ['copy "Declined"']
    assert not _is_reminded(page)


@pytest.mark.parametrize(("request_text", "language"), [("open the report", "en"), ("abrí el informe", "es")])
def test_a_wait_that_names_what_loads_keeps_its_limits_when_the_request_waits_for_nothing(request_text: str,
                                                                                         language: str) -> None:
    named, plain = _page('wait "the report loads"'), _page("wait")

    reports = [page.ask(request_text, language) for page in (named, plain)]

    assert reports[0].error == reports[1].error != ""
    assert named.reader.now == plain.reader.now < DECLINES_AT


def test_a_watch_whose_lines_the_screen_never_lets_run_ends_before_its_cost_limit() -> None:
    page = _page(WAITED_FOR)
    page.ex.run = lambda action, snapshot, language, wait=True: Result(STALE, action.line())

    report = page.ask(REQUEST)

    assert report.error == STUCK and len(report.actions) == MOST_DROPPED
