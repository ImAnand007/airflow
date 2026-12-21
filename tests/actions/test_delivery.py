from runtime import capabilities
from runtime.background import Delivery, Ports, Request, deliver, verify
from runtime.background.press import ACCEPTED
from runtime.background.scroll import KEYS_NOT_SENT, Paging, SCROLL_UNCONFIRMED

from .background_fakes import (KEY, NOTES, PRESS, FakeAX, FakeAS, FakeEvents, a_button, a_field,
                               key_request, ports, press_request, scroll_request, typing_request)

CANNOT_COMPLETE = -25204


class RaisingAfterPress(FakeAS):
    def __init__(self, nodes):
        super().__init__(nodes)

    def AXUIElementPerformAction(self, handle, action):
        self.performed.append((handle, action))
        self.nodes[handle]["AXTitle"] = "Listo"
        raise RuntimeError("the reply was lost")


class RaisingWrite(FakeAX):
    def set_attr(self, handle, name, value):
        self.sets.append((handle, name, value))
        raise RuntimeError("the reply was lost")


class SilentKeys(FakeEvents):
    def press(self, combo, pid):
        self.keys.append((combo, pid))
        return False


class StoppingReader:
    def __init__(self):
        self.stopped = False

    def pump(self, seconds=0.05):
        self.stopped = True


def readable_page():
    ax = FakeAX()
    ax.nodes["win"] = {"AXRole": "AXWindow", "AXChildren": ["area"]}
    ax.nodes["area"] = {"AXRole": "AXScrollArea", "AXChildren": [],
                        "AXVerticalScrollBar": "bar"}
    ax.nodes["bar"] = {"AXRole": "AXScrollBar", "AXValue": 0.5, "AXMinValue": 0.0,
                       "AXMaxValue": 1.0}

    return ax


def test_a_press_whose_native_call_raised_is_not_clicked_again():
    ax = FakeAX()
    a_button(ax)
    ax.AS = RaisingAfterPress(ax.nodes)
    events = FakeEvents()

    outcome = deliver(press_request(), ports(ax, events))

    assert outcome.ok and outcome.is_final and outcome.detail == ACCEPTED
    assert events.clicks == []


def test_a_press_the_app_did_not_answer_is_final():
    ax = FakeAX()
    a_button(ax)
    ax.AS.problem = CANNOT_COMPLETE

    outcome = deliver(press_request(), ports(ax, FakeEvents()))

    assert outcome.ok and outcome.is_final


def test_a_typing_timeout_never_replaces_the_whole_value_or_types_again():
    ax = FakeAX()
    a_field(ax, value="hola", selected="hola")
    ax.refusals["AXSelectedText"] = CANNOT_COMPLETE
    events = FakeEvents()

    outcome = deliver(typing_request(), ports(ax, events))

    assert outcome.ok and outcome.is_final and outcome.detail == ACCEPTED
    assert [change for change in ax.sets if change[1] != "AXFocused"] == [("f", "AXSelectedText", "mundo")]
    assert events.typed == []


def test_a_typing_that_raised_is_not_replaced_or_sent_through_the_process():
    ax = RaisingWrite()
    a_field(ax, value="hola")
    events = FakeEvents()

    outcome = deliver(typing_request(), ports(ax, events))

    assert outcome.ok and outcome.is_final and outcome.detail == ACCEPTED
    assert [change for change in ax.sets if change[1] != "AXFocused"] == [("f", "AXSelectedText", "mundo")]
    assert events.typed == []


def test_a_key_combo_is_verified_against_the_state_before_it_was_sent():
    ax = FakeAX()
    a_button(ax)
    events = FakeEvents()
    events.on_press = lambda combo: ax.nodes["b"].update(AXTitle="Listo")
    request = Request(target=NOTES, operation=KEY, handle="b", combo="cmd+s")

    outcome = deliver(request, ports(ax, events))

    assert outcome == Delivery("pid-events", True)


def test_paging_keys_that_were_not_sent_are_final_and_never_turn_the_wheel():
    events = SilentKeys()

    outcome = deliver(scroll_request("down"), ports(readable_page(), events))

    assert not outcome.ok and outcome.is_final and outcome.via == Paging.name
    assert outcome.detail == KEYS_NOT_SENT
    assert events.wheels == []


def test_an_unconfirmed_scroll_is_final_and_never_runs_another_strategy():
    ax = FakeAX()
    ax.nodes["win"] = {"AXRole": "AXWindow", "AXChildren": ["area"]}
    ax.nodes["area"] = {"AXRole": "AXScrollArea", "AXChildren": []}
    events = FakeEvents()

    outcome = deliver(scroll_request("down"), ports(ax, events))

    assert outcome.via == Paging.name and outcome.detail == SCROLL_UNCONFIRMED
    assert events.keys == [] and events.wheels == []


def test_a_process_click_never_uses_the_frame_of_a_gone_element():
    ax = FakeAX()
    ax.nodes["win"] = {"AXRole": "AXWindow"}
    events = FakeEvents()
    capabilities.mark_unverified(NOTES.bundle_id, PRESS, "ax-press")

    outcome = deliver(press_request(), ports(ax, events))

    assert not outcome.ok and outcome.is_final and outcome.target_gone
    assert outcome.detail == "the element is gone"
    assert events.clicks == []


def test_a_process_typing_never_falls_back_when_the_field_is_gone():
    ax = FakeAX()
    events = FakeEvents()

    outcome = deliver(typing_request(), ports(ax, events))

    assert not outcome.ok and outcome.is_final and outcome.target_gone
    assert events.typed == []


def test_verification_stops_when_the_user_stops_during_the_wait():
    reader = StoppingReader()
    port = Ports(FakeAX(), reader, None, lambda: reader.stopped)

    result = verify.until(port, lambda: reader.stopped)

    assert result is False
