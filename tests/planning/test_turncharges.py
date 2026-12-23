from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest

from runtime.session_types import Report
from runtime.watchadvice import WatchNote
from tests.planning.test_stoppedcharges import FINAL_USAGE, LINE, Month, ending, event
from tests.support.longtask_fakes import BoardSession

COST = 0.0002
PAID = ending(usage=FINAL_USAGE | {"cost": COST})
PRESS = {"choices": [{"delta": {"content": "press #1\n"}}]}
DONE = {"choices": [{"delta": {"content": "done\n"}}]}
QUIET = WatchNote("on watch", "", is_quiet=True)


@pytest.fixture
def month(tmp_path: Path) -> Iterator[Month]:
    month = Month(tmp_path)
    yield month

    month.close()


def accounted(month: Month, notes: list[str] | None = None) -> Report:
    """What a session counts for one turn of the planner."""
    dispatch = month.dispatch("openrouter")
    session, report = BoardSession(dispatch), Report(lang="en", transcript="request")
    list(dispatch.plan("en", "request", None, [], notes))
    session._account(report)
    session._account(report)

    return report


def test_a_turn_on_watch_that_two_models_answered_costs_both(month: Month) -> None:
    month.replies = [lambda: iter([event(PRESS), *PAID]), lambda: iter([event(PRESS), *PAID])]

    report = accounted(month, [QUIET])

    assert report.cost_usd == pytest.approx(2 * COST) and report.cloud_calls == len(report.brain_calls) == 2


def test_a_reply_that_went_silent_and_was_sent_again_makes_the_cost_the_least(month: Month) -> None:
    month.replies = [httpx.ReadTimeout("silent"), lambda: iter([event(DONE), *PAID])]

    report = accounted(month)

    assert report.cost_usd == pytest.approx(COST)
    assert [call["is_cost_unknown"] for call in report.brain_calls] == [True, False]


def test_a_request_that_the_service_never_took_is_not_counted(month: Month) -> None:
    month.replies = [httpx.ConnectError("lost"), lambda: iter([event(LINE), *PAID])]

    report = accounted(month)

    assert report.cloud_calls == len(report.brain_calls) == 1 and report.cost_usd == pytest.approx(COST)


def test_what_one_turn_was_charged_for_is_not_counted_in_the_next(month: Month) -> None:
    month.replies = [lambda: iter([event(PRESS), *PAID]) for _ in range(3)]
    dispatch, report = month.dispatch("openrouter"), Report(lang="en", transcript="request")
    session = BoardSession(dispatch)
    for notes in ([QUIET], []):
        list(dispatch.plan("en", "request", None, [], notes))
        session._account(report)

    assert report.cloud_calls == 3 and report.cost_usd == pytest.approx(3 * COST)
