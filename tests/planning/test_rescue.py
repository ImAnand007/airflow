from __future__ import annotations

from runtime.escalation import DEFAULT_MODEL, ESCALATION_MODEL
from runtime.progress.tracker import STUCK, UNVERIFIED
from tests.planning.test_escalation import Replay, Worker


def test_upgrade_still_requires_a_verified_effect() -> None:
    session = Replay([["Start"]], ["press #1", "press #1", "done"])

    report = session.handle("Try", "en")

    assert not report.finished and report.error == UNVERIFIED
    assert session.brain.models[:3] == [DEFAULT_MODEL, DEFAULT_MODEL, ESCALATION_MODEL]


def test_upgrade_can_finish_after_a_verified_effect() -> None:
    session = Replay([["Start"], ["Start"], ["Start"], ["Changed"]], ["press #1", "press #1", "press #2", "done"])

    report = session.handle("Try", "en")

    assert report.finished and report.no_effect_steps == 2
    assert session.brain.models == [DEFAULT_MODEL, DEFAULT_MODEL, ESCALATION_MODEL, DEFAULT_MODEL]


def test_a_refused_request_ends_without_upgrading_the_planner():
    session = Replay([["Start"]] * 4, ["press #1", "press #1"], Worker(refuse_on=2))

    report = session.handle("Try", "en")

    assert report.refused and not report.finished
    assert session.brain.escalations == [] and session.brain.escalated is None


def test_an_active_rescue_ends_the_task_when_the_readback_is_unverified() -> None:
    session = Replay([["Counter: 11"]] * 4, ["press #1"] * 4,
                     windows=["first", "first", "first", "second"])

    report = session.handle("Press add until the counter says 12", "en")

    assert report.error == UNVERIFIED
    assert session.brain.models == [DEFAULT_MODEL, DEFAULT_MODEL, ESCALATION_MODEL]


def test_a_loop_found_while_running_the_lines_still_reaches_the_rescue() -> None:
    session = Replay([["Counter: 11"]] * 24, ["press #1"] * 24, Worker(fails=True))

    report = session.handle("Press add until the counter says 12", "en")

    assert session.brain.escalations == [ESCALATION_MODEL]
    assert report.error == STUCK


def test_a_task_that_still_fails_after_the_rescue_gives_up_with_one_upgrade():
    session = Replay([["Start"]], ["press #1"] * 8)

    report = session.handle("Try", "en")

    assert report.error == STUCK
    assert session.brain.escalations == [ESCALATION_MODEL]
    assert session.brain.models.count(DEFAULT_MODEL) == 2
    assert session.brain.models.count(ESCALATION_MODEL) == 2
    assert session.brain.escalated is None                  # put back for the next task


def test_the_next_task_starts_on_the_default_model():
    session = Replay([["Start"]], ["press #1", "press #1", "press #1", "done"])
    session.handle("Try", "en")

    session.handle("Try again", "en")                       # replies exhausted: the planner says done

    assert session.brain.models[-1] == DEFAULT_MODEL
    assert session.brain.escalated is None


def test_the_rescue_of_a_task_that_goes_in_circles_lasts_while_it_opens_new_places_and_never_ends_it() -> None:
    ages = ["1 min", "1 min", "1 min", "2 min"]
    circle = [screen for age in ages for screen in (["Orders", age], ["Shipments"])][:-1]
    session = Replay([*circle, ["Rates"], ["Pickups"], ["Orders", "2 min"], ["Shipments"]],
                     ["press #1", "press #2"] * 3 + ["press #3", "press #4", "press #1", "press #2", "done"])

    report = session.handle("Rebook the pickup", "en")

    assert report.finished and not report.error
    assert session.brain.models == [DEFAULT_MODEL] * 6 + [ESCALATION_MODEL] * 4 + [DEFAULT_MODEL]
