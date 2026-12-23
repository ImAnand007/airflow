from __future__ import annotations

import time
from collections.abc import Callable

import pytest

from runtime.binding import Binding
from runtime.fast import Router
from runtime.live import LiveCommand
from runtime.longtask import AutomaticTurns
from runtime.moving.enums import Ending
from runtime.moving.limits import PlaceLimits
from runtime.moving.placewait import UNMET
from runtime.pointwords import Under
from runtime.snapshot import Element
from tests.moving.test_timedwait import TimedBoard
from tests.moving.worlds import Light, LiveSession, Worm, page
from tests.support.keyfakes import Keyboard
from tests.support.live_fakes import FakeSession

REACTION_IN_SECONDS = 0.2
REQUEST = "When the light turns on, press the space bar"
AT_THE_LIGHT = "wait #1 350 480"         # the surface of the page begins 120 points under the top of the window


def lit(comes_on_after: float | None, *replies: str, **made: object) -> tuple[Light, LiveSession]:
    light = Light(comes_on_after)
    session = LiveSession(*replies, draw=light.draw, **made)
    session.brain.on_asked = light.begin

    return light, session


def steered(worm: Worm, *replies: str) -> LiveSession:
    session = LiveSession(*replies, draw=worm.draw)
    session.ex.on_line = lambda action: worm.steer(action.text) if action.verb == "key" else None

    return session


def test_a_line_goes_out_when_something_gets_to_the_place_it_waits_for() -> None:
    worm = Worm(300.0, 300.0, "right")

    steered(worm, "look", "wait #1 700 180\nkey down\nlook", "done").handle("steer it to the exit", "en")

    _, turned_at, _, way = worm.turns[1]
    assert way == "down" and turned_at == pytest.approx(700, abs=REACTION_IN_SECONDS * worm.SPEED_IN_POINTS)


def test_the_waits_of_one_reply_follow_each_other() -> None:
    worm = Worm(300.0, 300.0, "right")

    steered(worm, "look", "wait #1 700 180\nkey down\nwait #1 700 280\nkey left\nlook", "done").handle("steer it", "en")

    assert [way for *_, way in worm.turns] == ["right", "down", "left"]
    assert worm.turns[2][2] == pytest.approx(400, abs=REACTION_IN_SECONDS * worm.SPEED_IN_POINTS)


def test_a_line_goes_out_when_a_quiet_window_changes_at_its_place_with_no_turn_in_between() -> None:
    light, session = lit(1.6, f"{AT_THE_LIGHT}\nkey space\nlook", "done")

    session.handle(REQUEST, "en")

    (line, is_at_once, sent_at), = session.ex.ran
    assert line == "key space" and is_at_once and len(session.brain.turns) == 2
    assert 0 <= sent_at - light.on_at <= REACTION_IN_SECONDS


def test_a_capture_that_fails_while_a_line_waits_is_a_look_that_was_missed() -> None:
    light, session = lit(1.6, f"{AT_THE_LIGHT}\nkey space\nlook", "done")
    capture, looks = session.picture_request.screen.capture_part, []

    def fails_every_other_time(number: int, part: tuple[float, float, float, float]) -> object:
        looks.append(part)
        if len(looks) % 2 == 0:
            raise OSError("the window server did not answer")
        return capture(number, part)

    session.picture_request.screen.capture_part = fails_every_other_time
    session.handle(REQUEST, "en")

    assert len(looks) > 2 and [line for line, *_ in session.ex.ran] == ["key space"]


def test_what_changed_while_the_planner_was_answering_is_not_waited_for_again() -> None:
    light, session = lit(0.3, f"{AT_THE_LIGHT}\nkey space\nlook", "done")
    began = time.monotonic()

    session.handle(REQUEST, "en")

    assert [line for line, _, _ in session.ex.ran] == ["key space"]
    assert session.ex.ran[0][2] - began < 2.0


def test_a_named_control_waits_for_its_place_and_is_checked_before_it_is_pressed() -> None:
    button = Element(2, "AXButton", "button", "Take", frame=[900.0, 300.0, 80.0, 30.0], in_web=True, handle="take")
    light, session = lit(1.6, f"{AT_THE_LIGHT}\npress #2\nlook", "done", shown=page(button))

    session.handle("When the light turns on, press Take", "en")

    (line, is_at_once, sent_at), = session.ex.ran
    assert (line, is_at_once) == ("press #2", False) and sent_at >= light.on_at


def test_a_click_on_the_very_place_that_changed_runs_on_what_came_there() -> None:
    light, (left, top, width, height) = Light(1.6), Light.PLACE
    button = Element(2, "AXButton", "button", "Take", frame=[left, top, width, height], in_web=True, handle="take")
    session = LiveSession(f"{AT_THE_LIGHT}\npress #1 350 480\nlook", "done", draw=light.draw, shown=page(button))
    session.brain.on_asked = light.begin
    session.reader.element_at = lambda pid, x, y: button.handle
    session.ex.read_point = lambda reader, pid, x, y: Under(words=button.label)

    session.handle("When the light turns on, take it", "en")

    (line, is_at_once, sent_at), = session.ex.ran
    assert (line, is_at_once) == ("press #1 350 480", False) and sent_at >= light.on_at


def test_a_look_after_a_wait_for_a_place_waits_too() -> None:
    light, session = lit(1.6, f"{AT_THE_LIGHT}\nlook", "done")

    session.handle(REQUEST, "en")

    assert session.brain.turns[1]["at"] >= light.on_at


def test_a_reply_that_ends_in_a_wait_for_a_place_is_followed_by_a_turn_once_it_changed() -> None:
    light, session = lit(1.6, AT_THE_LIGHT, "key space\nlook", "done")

    session.handle(REQUEST, "en")

    assert session.brain.turns[1]["at"] >= light.on_at and [line for line, *_ in session.ex.ran] == ["key space"]


def test_a_place_already_passed_ends_the_reply_and_the_planner_is_told() -> None:
    worm = Worm(300.0, 300.0, "right")
    session = steered(worm, "key right\nlook", "wait #1 310 180\nkey down\nlook", "key up\nlook", "done")

    session.handle("steer it to the exit", "en")

    assert [line for line, *_ in session.ex.ran] == ["key right", "key up"]
    assert any(UNMET[Ending.PASSED] in line for line in session.brain.turns[2]["history"])


def test_a_stop_ends_the_wait_for_a_place_at_once() -> None:
    light, session = lit(None, f"{AT_THE_LIGHT}\nkey space\nlook", "done")
    pump, stopped_at = session.reader.pump, []

    def pump_and_stop(seconds: float) -> None:
        pump(seconds)
        if session.brain.turns and time.monotonic() - session.brain.turns[0]["at"] > 1.5 and not stopped_at:
            stopped_at.append(time.monotonic())
            session.ex.stop.set()

    session.reader.pump = pump_and_stop
    report = session.handle(REQUEST, "en")

    assert report.stopped and session.ex.ran == [] and time.monotonic() - stopped_at[0] < 0.3


def test_nothing_is_sent_when_another_window_comes_to_the_front_during_the_wait() -> None:
    light, session = lit(2.0, f"{AT_THE_LIGHT}\nkey space\nlook", "done")
    pump = session.reader.pump

    def pump_and_open(seconds: float) -> None:
        pump(seconds)
        if light.on_at is not None and time.monotonic() > light.on_at - 0.8:
            session.reader.binding = Binding("other", (0,), "page", "https://other.example.org/")

    session.reader.pump = pump_and_open
    session.handle(REQUEST, "en")

    assert session.ex.ran == []


def test_the_planner_is_told_that_nothing_came_and_the_task_stays_on_watch() -> None:
    light, session = lit(0.4, *[f"{AT_THE_LIGHT}\nkey space\nlook"] * 8, "done")
    session.brain.on_asked = lambda: light.begin() if len(session.brain.turns) == 3 else None       # while its wait looks
    session.place_limits = PlaceLimits(watched_in_seconds=1.2)

    report = session.handle(REQUEST, "en", max_rounds=AutomaticTurns(2))

    turns = session.brain.turns
    nothing_came = UNMET[Ending.NEVER].format(seconds=1.2)
    assert sum(nothing_came in line for line in turns[2]["history"]) == 2 and len(turns) > 3
    assert "key space" in [line for line, *_ in session.ex.ran] and not report.error


@pytest.mark.parametrize(("request_text", "is_sent"), [(REQUEST, True), ("Press the space bar", False)])
def test_a_place_is_waited_for_longer_when_the_request_depends_on_what_has_not_happened_yet(
        request_text: str, is_sent: bool) -> None:
    light, session = lit(3.0, f"{AT_THE_LIGHT}\nkey space\nlook", "done")
    session.place_limits = PlaceLimits(quiet_in_seconds=0.5, watched_in_seconds=10.0)

    session.handle(request_text, "en")

    assert [line for line, *_ in session.ex.ran] == ["key space"] * is_sent


def test_a_window_with_no_picture_ends_the_task_instead_of_asking_for_ever() -> None:
    board = TimedBoard(*["wait #1 5 5\npress #1"] * 12)

    report = board.handle(REQUEST, "en", max_rounds=AutomaticTurns(16))

    assert board.ex.ran == [] and report.error and len(board.brain.turns) <= 4
    assert any(UNMET[Ending.UNSEEN] in line for line in board.told(1))


class ReviewingBrain:
    """A local selector that can compare names, with which every line of a command is reviewed."""

    cloud = False

    def similarities(self, text: str, labels: list[str]) -> list[float]:
        return [0.1 for _ in labels]

    def resolve_reference(self, text: str) -> str:
        return "NONE"


def commanded(session: LiveSession, request: pytest.FixtureRequest) -> LiveCommand:
    """The command loop over a session, with the review and the policy it runs with on a Mac."""
    local = FakeSession()
    local.brain = ReviewingBrain()
    screen = session.picture_request.screen
    command = LiveCommand(local, session.ex, router=Router(), log=lambda *_: None, cloud=session,
                          decide=lambda note: None, forget=lambda: 0)
    command.picture_request.screen = screen
    request.addfinalizer(command.close)

    return command


def test_the_command_loop_sends_a_line_when_its_place_changes(request: pytest.FixtureRequest) -> None:
    hands: Callable[[object], Keyboard] = lambda reader: Keyboard(reader, "direct")
    light, session = lit(1.6, f"{AT_THE_LIGHT}\nkey space\nlook", "done", hands=hands)
    sent_at, press = [], session.ex._press
    session.ex._press = lambda combo: (sent_at.append(time.monotonic()), press(combo))[1]
    command = commanded(session, request)

    command.finish(REQUEST, "en")

    assert session.ex.pressed == ["space"] and len(session.brain.turns) == 2
    assert 0 <= sent_at[0] - light.on_at <= REACTION_IN_SECONDS


def test_the_command_loop_turns_what_moves_at_its_place(request: pytest.FixtureRequest) -> None:
    worm = Worm(300.0, 300.0, "right")
    session = LiveSession("wait #1 560 180\nkey down\nlook", "done", draw=worm.draw,
                          hands=lambda reader: Keyboard(reader, "direct"))
    press = session.ex._press
    session.ex._press = lambda combo: (worm.steer(combo), press(combo))[1]

    commanded(session, request).finish("Press the arrow keys to take the worm to the exit", "en")

    assert session.ex.pressed == ["down"]
    assert worm.turns[1][1] == pytest.approx(560, abs=REACTION_IN_SECONDS * worm.SPEED_IN_POINTS)
