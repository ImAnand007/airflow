from runtime.effects import Effect
from runtime import capabilities
from runtime.background import Delivery, deliver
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
