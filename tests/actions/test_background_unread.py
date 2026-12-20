from runtime import settling
from runtime.background import Delivery, Request, as_result, deliver
from runtime.background.press import ACCEPTED
from runtime.background.scroll import wheel_in_steps
from runtime.capabilities import BackgroundOperation
from runtime.result import DONE, FAILED
from runtime.scroll import Scroller, direction_delta

from .background_fakes import (NOTES, FakeAX, FakeEvents, a_button, a_field, key_request, ports,
                               press_request, typing_request)

ACTION_UNSUPPORTED = -25206
INVALID_ELEMENT = -25202
LONG_TURN = 24000.0
POINTER_STEP = 400.0


class StubbornField(FakeAX):
    def set_attr(self, handle, name, value):
        self.sets.append((handle, name, value))
        return 0


class RecordingEvents:
    def __init__(self, height: float = 1000.0):
        self.height, self.steps = height, []

    def wheel(self, dy: float) -> None:
        self.steps.append(dy)

    def screen_height(self) -> float:
        return self.height


def test_a_key_with_nothing_to_read_back_says_it_was_not_read():
    events = FakeEvents()

    outcome = deliver(key_request("cmd+s"), ports(FakeAX(), events))

    assert outcome == Delivery("pid-events", True, ACCEPTED)
    result = as_result(outcome, "key cmd+s")
    assert result is not None and result.status == DONE
    assert not settling.effect_was_read_back(result.detail)
    assert events.keys == [("cmd+s", NOTES.pid)]


def test_a_text_with_nothing_to_read_back_says_it_was_not_read():
    events = FakeEvents()
    request = Request(target=NOTES, operation=BackgroundOperation.TYPE_TEXT, text="mundo")

    outcome = deliver(request, ports(FakeAX(), events))

    assert outcome == Delivery("pid-events", True, ACCEPTED)
    assert events.typed == [("mundo", NOTES.pid)]


def test_a_field_that_keeps_its_own_text_is_not_sent_the_text_twice():
    ax = StubbornField()
    a_field(ax, value="hola")
    events = FakeEvents()

    outcome = deliver(typing_request(), ports(ax, events))

    assert outcome.ok and outcome.is_final and outcome.detail == ACCEPTED
    assert events.typed == []


def test_a_click_the_process_does_not_confirm_is_not_posted_twice():
    ax = FakeAX()
    a_button(ax)
    ax.AS.actions["b"] = ["AXPress"]
    ax.AS.problem = ACTION_UNSUPPORTED
    events = FakeEvents()

    outcome = deliver(press_request(), ports(ax, events))

    assert outcome.ok and outcome.is_final and outcome.detail == ACCEPTED
    assert outcome.via == "pid-events"
    assert events.clicks == [(120.0, 110.0, NOTES.pid)]


def test_a_text_the_process_does_not_confirm_is_not_sent_twice():
    ax = FakeAX()
    ax.nodes["f"] = {"AXRole": "AXTextField"}
    events = FakeEvents()

    outcome = deliver(typing_request(), ports(ax, events))

    assert outcome.ok and outcome.is_final and outcome.detail == ACCEPTED
    assert outcome.via == "pid-events"
    assert events.typed == [("mundo", NOTES.pid)]


def test_an_invalid_element_is_a_failure_that_says_the_element_is_gone():
    ax = FakeAX()
    a_button(ax)
    ax.AS.actions["b"] = ["AXPress"]
    ax.AS.problem = INVALID_ELEMENT
    events = FakeEvents()

    outcome = deliver(press_request(frame=None), ports(ax, events))

    assert not outcome.ok and outcome.is_final and outcome.detail == "the element is gone"
    result = as_result(outcome, "press #1")
    assert result is not None and result.status == FAILED
    assert events.clicks == []


def test_the_process_wheel_is_turned_in_the_same_steps_as_the_pointer_one():
    recorder = RecordingEvents()
    Scroller(recorder).edge("bottom")
    steps: list[float] = []

    wheel_in_steps(steps.append, direction_delta("bottom", recorder.height))

    assert steps == recorder.steps


def test_a_long_process_wheel_turn_goes_out_in_small_steps():
    steps: list[float] = []

    wheel_in_steps(steps.append, direction_delta("bottom", 1000.0))

    assert sum(steps) == -LONG_TURN
    assert len(steps) > 1
    assert all(abs(step) <= POINTER_STEP for step in steps)
