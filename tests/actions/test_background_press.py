import pytest

from runtime.effects import Effect
from runtime import capabilities
from runtime.background import Delivery, Request, deliver
from runtime.background.press import ACCEPTED

GENERAL_FAILURE = -25200

from .background_fakes import PRESS, NOTES, FakeAX, FakeEvents, a_button, ports, press_request


def test_a_press_is_delivered_through_accessibility_and_read_back():
    ax = FakeAX()
    a_button(ax)
    ax.AS.actions["b"] = ["AXPress"]
    ax.AS.effect = lambda handle, action: ax.nodes["b"].update(AXTitle="Listo")

    outcome = deliver(press_request(), ports(ax))

    assert outcome == Delivery("ax-press", True, effect=Effect.VERIFIED)
    assert ax.AS.performed == [("b", "AXPress")]


def test_a_press_the_app_accepted_is_never_repeated_through_process_events():
    ax = FakeAX()
    a_button(ax)
    ax.AS.actions["b"] = ["AXPress"]
    events = FakeEvents()

    outcome = deliver(press_request(), ports(ax, events))

    assert outcome == Delivery("ax-press", True, ACCEPTED)
    assert events.clicks == []


@pytest.mark.parametrize("role", ["AXTextField", "AXStaticText", "AXRow", "AXButton", "AXGroup"])
@pytest.mark.parametrize("actions", [["AXShowMenu"], ["AXShowMenu", "AXConfirm"], ["AXIncrement", "AXShowMenu"]])
def test_a_control_that_offers_its_context_menu_and_no_press_is_clicked_instead(role, actions):
    ax = FakeAX()
    ax.nodes["b"] = {"AXRole": role, "AXTitle": "Archivo"}
    ax.AS.actions["b"] = actions
    events = FakeEvents()

    outcome = deliver(press_request(), ports(ax, events))

    assert outcome.ok and ax.AS.performed == []
    assert events.clicks == [(120.0, 110.0, NOTES.pid)]


def test_a_control_that_offers_only_its_context_menu_and_is_not_at_its_place_is_left_alone():
    ax = FakeAX()
    a_button(ax)
    ax.AS.actions["b"] = ["AXShowMenu"]
    events = FakeEvents()

    outcome = deliver(press_request(is_at_point=lambda x, y: False), ports(ax, events))

    assert not outcome.ok
    assert ax.AS.performed == [] and events.clicks == []
    assert not capabilities.was_unverified(NOTES.bundle_id, PRESS, "ax-press")


@pytest.mark.parametrize("role", ["AXPopUpButton", "AXMenuButton"])
def test_a_list_of_choices_that_offers_only_its_menu_shows_its_choices(role):
    ax = FakeAX()
    ax.nodes["b"] = {"AXRole": role, "AXTitle": "Archivo"}
    ax.AS.actions["b"] = ["AXShowMenu"]
    events = FakeEvents()

    outcome = deliver(press_request(), ports(ax, events))

    assert outcome.ok and events.clicks == []
    assert ax.AS.performed == [("b", "AXShowMenu")]


def test_a_press_the_accessibility_bridge_refuses_goes_to_the_process():
    ax = FakeAX()
    a_button(ax)
    ax.AS.actions["b"] = ["AXPress"]
    ax.AS.problem = -25206
    events = FakeEvents()
    events.on_click = lambda: ax.nodes["b"].update(AXTitle="Listo")

    outcome = deliver(press_request(), ports(ax, events))

    assert outcome == Delivery("pid-events", True, effect=Effect.VERIFIED)
    assert ax.AS.performed == [("b", "AXPress")]


def test_a_control_that_is_not_what_its_place_shows_is_never_clicked():
    ax = FakeAX()
    a_button(ax)
    ax.AS.actions["b"] = ["AXPress"]
    ax.AS.problem = -25206
    events = FakeEvents()
    asked = []

    outcome = deliver(press_request(is_at_point=lambda x, y: asked.append((x, y))), ports(ax, events))

    assert not outcome.ok
    assert asked == [(120.0, 110.0)] and events.clicks == []
    assert not capabilities.was_unverified(NOTES.bundle_id, PRESS, "pid-events")


def test_a_press_nobody_gave_a_hit_test_is_never_clicked():
    ax = FakeAX()
    a_button(ax)
    ax.AS.problem = -25206
    events = FakeEvents()

    outcome = deliver(Request(NOTES, PRESS, handle="b", frame=(100.0, 100.0, 40.0, 20.0)), ports(ax, events))

    assert not outcome.ok and events.clicks == []


def test_a_stop_during_the_hit_test_sends_no_click():
    ax = FakeAX()
    a_button(ax)
    ax.AS.problem = -25206
    events = FakeEvents()
    stopped = []

    outcome = deliver(press_request(is_at_point=lambda x, y: not stopped.append(True)),
                      ports(ax, events, stop=lambda: bool(stopped)))

    assert outcome.is_stopped and events.clicks == []


def test_an_accepted_press_with_nothing_read_back_says_so():
    ax = FakeAX()
    a_button(ax)
    ax.AS.actions["b"] = ["AXPress"]

    outcome = deliver(press_request(), ports(ax, FakeEvents()))

    assert outcome.ok and outcome.detail == ACCEPTED
    assert not capabilities.was_unverified(NOTES.bundle_id, PRESS, "ax-press")


def test_a_strategy_that_failed_stays_skipped_for_the_session():
    ax = FakeAX()
    a_button(ax)
    ax.AS.actions["b"] = ["AXPress"]
    ax.AS.problem = GENERAL_FAILURE
    events = FakeEvents()

    deliver(press_request(), ports(ax, events))
    assert capabilities.was_unverified(NOTES.bundle_id, PRESS, "ax-press")

    ax.AS.problem = 0
    ax.AS.effect = lambda handle, action: ax.nodes["b"].update(AXTitle="Listo")
    outcome = deliver(press_request(), ports(ax, events))

    assert outcome.via == "pid-events"
    assert ax.AS.performed == [("b", "AXPress")]


def test_delivery_never_touches_the_pointer_or_takes_the_front():
    ax = FakeAX()
    a_button(ax)
    ax.AS.actions["b"] = ["AXPress"]
    ax.AS.effect = lambda handle, action: ax.nodes["b"].update(AXTitle="Listo")

    deliver(press_request(), ports(ax, FakeEvents()))

    assert ("app41", "AXFrontmost", True) not in ax.sets
    assert not [change for change in ax.sets if "Focused" in change[1]]
