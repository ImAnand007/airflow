"""A press delivered inside the target process: accessibility first, then process events.

Every test uses fakes: the accessibility layer is a dictionary, the events are recorded, and no
app, pointer, window or event of this Mac is touched.
"""
from runtime import capabilities
from runtime.background import Delivery, deliver

from .background_fakes import PRESS, NOTES, FakeAX, FakeEvents, a_button, ports, press_request


def test_a_press_is_delivered_through_accessibility_and_read_back():
    ax = FakeAX()
    a_button(ax)
    ax.AS.actions["b"] = ["AXPress"]
    ax.AS.effect = lambda handle, action: ax.nodes["b"].update(AXTitle="Listo")

    outcome = deliver(press_request(), ports(ax))

    assert outcome == Delivery("ax-press", True)
    assert ax.AS.performed == [("b", "AXPress")]


def test_a_press_that_verifies_nothing_falls_to_process_events_once():
    ax = FakeAX()
    a_button(ax)
    ax.AS.actions["b"] = ["AXPress"]
    events = FakeEvents()
    events.on_click = lambda: ax.nodes["b"].update(AXTitle="Listo")

    outcome = deliver(press_request(), ports(ax, events))

    assert outcome == Delivery("pid-events", True)
    assert events.clicks == [(120.0, 110.0, 41)]


def test_a_press_the_accessibility_bridge_refuses_goes_to_the_process():
    ax = FakeAX()
    a_button(ax)
    ax.AS.actions["b"] = ["AXPress"]
    ax.AS.problem = -25206
    events = FakeEvents()
    events.on_click = lambda: ax.nodes["b"].update(AXTitle="Listo")

    outcome = deliver(press_request(), ports(ax, events))

    assert outcome == Delivery("pid-events", True)
    assert ax.AS.performed == [("b", "AXPress")]


def test_a_press_that_cannot_be_verified_is_not_reported_as_delivered():
    ax = FakeAX()
    a_button(ax)
    ax.AS.actions["b"] = ["AXPress"]

    outcome = deliver(press_request(), ports(ax, FakeEvents()))

    assert not outcome.ok


def test_a_strategy_that_failed_verification_stays_skipped_for_the_session():
    ax = FakeAX()
    a_button(ax)
    ax.AS.actions["b"] = ["AXPress"]
    events = FakeEvents()

    deliver(press_request(), ports(ax, events))
    assert capabilities.was_unverified(NOTES.bundle_id, PRESS, "ax-press")

    ax.AS.effect = lambda handle, action: ax.nodes["b"].update(AXTitle="Listo")
    outcome = deliver(press_request(), ports(ax, events))

    assert not outcome.ok and outcome.via == "none" and len(ax.AS.performed) == 1


def test_delivery_never_touches_the_pointer_or_takes_the_front():
    ax = FakeAX()
    a_button(ax)
    ax.AS.actions["b"] = ["AXPress"]
    ax.AS.effect = lambda handle, action: ax.nodes["b"].update(AXTitle="Listo")

    deliver(press_request(), ports(ax, FakeEvents()))

    assert ("app41", "AXFrontmost", True) not in ax.sets
    assert not [change for change in ax.sets if "Focused" in change[1]]
