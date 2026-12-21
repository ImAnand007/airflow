from runtime.background import Delivery, Request, deliver
from runtime.background.press import ACCEPTED
from runtime.background.scroll import SCROLL_UNCONFIRMED
from runtime.capabilities import mark_unverified
from runtime.effects import Effect

from .background_fakes import (NOTES, SCROLL, TYPING, FakeAS, FakeAX, FakeEvents, a_button, a_field,
                               ports, press_request, typing_request)


class StopOnReadAX(FakeAX):
    def __init__(self, stop, trigger):
        super().__init__()
        self.stop = stop
        self.trigger = trigger

    def attr_raw(self, handle, name):
        if self.trigger(handle, name):
            self.stop[0] = True
        return super().attr_raw(handle, name)

    attr = attr_raw


class StopAfterRefusedInsertAX(FakeAX):
    def __init__(self, stop):
        super().__init__()
        self.stop = stop
        self.refused = False

    def attr_raw(self, handle, name):
        if self.refused and name == "AXValue":
            self.stop[0] = True
        return super().attr_raw(handle, name)

    attr = attr_raw

    def set_attr(self, handle, name, value):
        if name == "AXSelectedText":
            self.sets.append((handle, name, value))
            self.refused = True
            return -25205
        return super().set_attr(handle, name, value)


class RaisingText:
    def string(self):
        raise RuntimeError("converter failed")


class FailingSelectedTextAX(FakeAX):
    def __init__(self):
        super().__init__()
        self.fail_selected = False

    def attr_raw(self, handle, name):
        if name == "AXSelectedText" and self.fail_selected:
            return RaisingText()
        return super().attr_raw(handle, name)

    attr = attr_raw

    def set_attr(self, handle, name, value):
        result = super().set_attr(handle, name, value)
        if name in ("AXSelectedText", "AXValue") and result == 0:
            self.fail_selected = True
        return result


class FailingEvents(FakeEvents):
    def __init__(self, ax, value=None, raises=False):
        super().__init__()
        self.ax = ax
        self.value = value
        self.raises = raises

    def type_text(self, text, pid):
        self.typed.append((text, pid))
        if self.value is not None:
            self.ax.nodes["f"]["AXValue"] = self.value
        if self.raises:
            raise RuntimeError("posting failed")
        return False


def test_a_stop_raised_during_a_pre_write_read_prevents_the_insert():
    stop = [False]
    ax = StopOnReadAX(stop, lambda handle, name: name == "AXSelectedTextRange")
    a_field(ax, value="hola", selected="")

    outcome = deliver(typing_request(), ports(ax, stop=lambda: stop[0]))

    assert outcome.is_stopped and outcome.effect is Effect.STOPPED
    assert not [change for change in ax.sets if change[1] in ("AXSelectedText", "AXValue")]


def test_a_stop_raised_while_checking_focus_prevents_focus_and_the_insert():
    stop = [False]
    ax = StopOnReadAX(stop, lambda handle, name: name == "AXFocused")
    a_field(ax, value="hola", selected="")

    outcome = deliver(typing_request(), ports(ax, stop=lambda: stop[0]))

    assert outcome.is_stopped and outcome.effect is Effect.STOPPED
    assert ax.sets == []


def test_a_stop_raised_while_reading_the_whole_selection_prevents_the_value_write():
    stop = [False]
    ax = StopAfterRefusedInsertAX(stop)
    a_field(ax, value="hola", selected="hola")

    outcome = deliver(typing_request(), ports(ax, stop=lambda: stop[0]))

    assert outcome.is_stopped and outcome.effect is Effect.STOPPED
    assert not [change for change in ax.sets if change[1] == "AXValue"]


def test_a_stop_raised_before_pid_typing_prevents_the_type_call():
    stop = [False]
    ax = StopOnReadAX(stop, lambda handle, name: name == "AXValue")
    a_field(ax, value="hola", selected="")
    events = FakeEvents()
    mark_unverified(NOTES.bundle_id, TYPING, "ax-insert")

    outcome = deliver(typing_request(), ports(ax, events, stop=lambda: stop[0]))

    assert outcome.is_stopped and outcome.effect is Effect.STOPPED
    assert events.typed == []


def test_a_stop_raised_while_reading_before_a_press_prevents_the_action():
    stop = [False]
    ax = StopOnReadAX(stop, lambda handle, name: name == "AXChildren")
    a_button(ax)

    outcome = deliver(press_request(), ports(ax, stop=lambda: stop[0]))

    assert outcome.is_stopped and outcome.effect is Effect.STOPPED
    assert ax.AS.performed == []


def test_a_failed_selected_text_read_after_an_insert_is_uncertain():
    ax = FailingSelectedTextAX()
    a_field(ax, value="hola", selected="")

    outcome = deliver(typing_request(), ports(ax))

    assert outcome == Delivery("ax-insert", True, ACCEPTED, is_final=True, effect=Effect.UNCERTAIN)


def test_a_failed_selected_text_read_after_a_whole_write_is_uncertain():
    ax = FailingSelectedTextAX()
    a_field(ax, value="hola", selected="hola")
    ax.refusals["AXSelectedText"] = -25205

    outcome = deliver(typing_request(), ports(ax))

    assert outcome == Delivery("ax-value", True, ACCEPTED, is_final=True, effect=Effect.UNCERTAIN)


def test_a_pid_typing_that_fails_after_partial_text_is_terminal_and_partial():
    ax = FakeAX()
    a_field(ax, value="hola", selected="")
    ax.refusals["AXSelectedText"] = -25205
    events = FailingEvents(ax, value="holamun")

    outcome = deliver(typing_request(), ports(ax, events))

    assert not outcome.ok and outcome.is_final and not outcome.verified
    assert outcome.effect is Effect.PARTIAL
    assert events.typed == [("mundo", NOTES.pid)]


def test_a_pid_typing_that_raises_after_partial_text_is_terminal_and_partial():
    ax = FakeAX()
    a_field(ax, value="hola", selected="")
    ax.refusals["AXSelectedText"] = -25205
    events = FailingEvents(ax, value="holamun", raises=True)

    outcome = deliver(typing_request(), ports(ax, events))

    assert not outcome.ok and outcome.is_final and not outcome.verified
    assert outcome.effect is Effect.PARTIAL
    assert events.typed == [("mundo", NOTES.pid)]


def test_a_scroll_whose_position_read_fails_after_the_action_is_not_verified():
    ax = FakeAX()
    ax.nodes["e"] = {"AXRole": "AXGroup", "AXPosition": [0.0, 100.0], "AXSize": [100.0, 20.0]}
    ax.AS.effect = lambda handle, action: ax.nodes["e"].pop("AXPosition")
    request = Request(target=NOTES, operation=SCROLL, handle="e", direction="down")

    outcome = deliver(request, ports(ax, FakeEvents()))

    assert not outcome.ok and not outcome.verified and outcome.effect is Effect.UNCERTAIN
    assert outcome.detail == SCROLL_UNCONFIRMED


def test_a_scroll_whose_place_cannot_be_read_before_the_action_is_not_verified():
    ax = FakeAX()
    ax.nodes["e"] = {"AXRole": "AXGroup"}
    ax.AS.effect = lambda handle, action: ax.nodes["e"].update(
        AXPosition=[0.0, 100.0], AXSize=[100.0, 20.0])
    request = Request(target=NOTES, operation=SCROLL, handle="e", direction="down")

    outcome = deliver(request, ports(ax, FakeEvents()))

    assert not outcome.ok and not outcome.verified and outcome.effect is Effect.UNCERTAIN


class StopOnActionNames(FakeAS):
    stopped = False

    def AXUIElementCopyActionNames(self, handle: object, output: object) -> tuple[int, list[str]]:
        self.stopped = True
        return 0, ["AXPress"]


def test_stop_during_action_lookup_prevents_press() -> None:
    ax = FakeAX()
    ax.AS = StopOnActionNames(ax.nodes)
    a_button(ax)
    outcome = deliver(press_request(), ports(ax, stop=lambda: ax.AS.stopped))
    assert outcome.is_stopped
    assert not ax.AS.performed


def test_failed_targetless_post_cannot_continue_or_retry() -> None:
    ax = FakeAX()
    events = FailingEvents(ax)
    outcome = deliver(Request(target=NOTES, operation=TYPING, text="abc"), ports(ax, events))
    assert not outcome.ok and outcome.is_final and outcome.effect == Effect.UNCERTAIN
    assert events.typed == [("abc", NOTES.pid)]


def test_undecodable_selection_does_not_mean_the_control_is_gone() -> None:
    from runtime.background.text import read_text_state

    ax = FailingSelectedTextAX()
    a_field(ax, value="previous", selected="")
    ax.fail_selected = True
    state = read_text_state(ax, "f")
    assert not state.is_stale and not state.is_readable
