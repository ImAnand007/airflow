from runtime import capabilities
from runtime.background import Delivery, Ports, Request, as_result, deliver, verify
from runtime.background.press import ACCEPTED
from runtime.background.scroll import (KEYS_NOT_SENT, PAGE_DID_NOT_MOVE, Paging, SCROLL_UNCONFIRMED,
                                       WHEEL)
from runtime.effects import Effect
from runtime.result import STOPPED

from .background_fakes import (KEY, NOTES, PRESS, SCROLL, FakeAX, FakeAS, FakeEvents, a_button,
                               a_field, key_request, ports, press_request, scroll_request,
                               typing_request)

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


class StopOnPressAS(FakeAS):
    def __init__(self, nodes, reader):
        super().__init__(nodes)
        self.reader = reader

    def AXUIElementPerformAction(self, handle, action):
        self.performed.append((handle, action))
        self.reader.stopped = True
        return -25206


class IgnoringWrite(FakeAX):
    def set_attr(self, handle, name, value):
        if name == "AXSelectedText":
            return 0
        return super().set_attr(handle, name, value)


def stopping_ports(ax, events):
    reader = StoppingReader()
    return Ports(ax, reader, events, lambda: reader.stopped)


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

    assert outcome == Delivery("pid-events", True, effect=Effect.VERIFIED)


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


def test_a_stop_before_a_delivery_posts_nothing() -> None:
    events = FakeEvents()
    reader = StoppingReader()
    reader.stopped = True
    port = Ports(readable_page(), reader, events, lambda: reader.stopped)

    outcome = deliver(scroll_request("down"), port)

    assert outcome.is_stopped and not outcome.ok and outcome.is_final
    assert events.keys == [] and events.wheels == []


def test_a_stop_while_paging_is_read_back_never_turns_the_wheel() -> None:
    events = FakeEvents()

    outcome = deliver(scroll_request("down"), stopping_ports(readable_page(), events))

    assert outcome.is_stopped and not outcome.ok and outcome.via == Paging.name
    assert outcome.detail != PAGE_DID_NOT_MOVE
    assert events.keys == [("pagedown", NOTES.pid)] and events.wheels == []


def test_a_stop_while_the_wheel_is_read_back_is_stopped_and_not_repeated() -> None:
    events = FakeEvents()
    capabilities.mark_unverified(NOTES.bundle_id, SCROLL, Paging.name)

    outcome = deliver(scroll_request("down"), stopping_ports(readable_page(), events))

    assert outcome.is_stopped and not outcome.ok and outcome.via == WHEEL
    assert len(events.wheels) == 1 and events.keys == []


def test_a_stop_during_press_read_back_is_not_accepted_or_clicked_again() -> None:
    ax = FakeAX()
    a_button(ax)
    events = FakeEvents()

    outcome = deliver(press_request(), stopping_ports(ax, events))

    assert outcome.is_stopped and not outcome.ok and ax.AS.performed == [("b", "AXPress")]
    assert events.clicks == []
    assert as_result(outcome, "press #1").status == STOPPED


def test_a_stop_after_an_unsupported_press_never_falls_through_to_the_click() -> None:
    ax = FakeAX()
    a_button(ax)
    reader = StoppingReader()
    ax.AS = StopOnPressAS(ax.nodes, reader)
    events = FakeEvents()
    port = Ports(ax, reader, events, lambda: reader.stopped)

    outcome = deliver(press_request(), port)

    assert outcome.is_stopped and outcome.via == "ax-press"
    assert events.clicks == [] and ax.AS.performed == [("b", "AXPress")]


def test_a_stop_while_keys_are_read_back_is_not_accepted_as_success() -> None:
    ax = FakeAX()
    a_button(ax)
    events = FakeEvents()
    request = Request(target=NOTES, operation=KEY, handle="b", combo="cmd+s")

    outcome = deliver(request, stopping_ports(ax, events))

    assert outcome.is_stopped and not outcome.ok
    assert events.keys == [("cmd+s", NOTES.pid)]
    assert as_result(outcome, "key cmd+s").status == STOPPED


def test_a_stop_while_typing_is_read_back_never_types_again() -> None:
    ax = IgnoringWrite()
    a_field(ax, value="hola")
    events = FakeEvents()

    outcome = deliver(typing_request(), stopping_ports(ax, events))

    assert outcome.is_stopped and not outcome.ok
    assert events.typed == []
