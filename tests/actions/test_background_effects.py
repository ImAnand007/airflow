from runtime.background import Delivery, Ports, Request, as_result, deliver
from runtime.background.press import ACCEPTED, TARGET_GONE
from runtime.background.schema import stopped_delivery
from runtime.background.scroll import PAGE_DID_NOT_MOVE, SCROLL_UNCONFIRMED
from runtime.effects import Effect
from runtime.result import DONE, FAILED, STOPPED, Result

from .background_fakes import (KEY, NOTES, FakeAX, FakeEvents, a_button, a_field, key_request, ports,
                               press_request, scroll_request, typing_request)


class StubbornField(FakeAX):
    def set_attr(self, handle, name, value):
        self.sets.append((handle, name, value))
        return 0


class RefusingEvents(FakeEvents):
    def type_text(self, text, pid):
        self.typed.append((text, pid))
        return False


class StoppingReader:
    def __init__(self):
        self.stopped = False

    def pump(self, seconds=0.05):
        self.stopped = True


class RangeAX(FakeAX):
    def set_attr(self, handle, name, value):
        if name != "AXSelectedText":
            return super().set_attr(handle, name, value)
        self.sets.append((handle, name, value))
        node = self.nodes[handle]
        location, length = node.get("AXSelectedTextRange", (0, 0))
        units = str(node.get("AXValue") or "").encode("utf-16-le")
        head = units[:location * 2].decode("utf-16-le")
        tail = units[(location + length) * 2:].decode("utf-16-le")
        node["AXValue"] = head + str(value) + tail
        node["AXSelectedTextRange"] = (location + len(str(value).encode("utf-16-le")) // 2, 0)
        node["AXSelectedText"] = ""
        return 0


def readable_bar(value=0.5, minimum=0.0, maximum=1.0):
    ax = FakeAX()
    ax.nodes["win"] = {"AXRole": "AXWindow", "AXChildren": ["area"]}
    ax.nodes["area"] = {"AXRole": "AXScrollArea", "AXChildren": [], "AXVerticalScrollBar": "bar"}
    ax.nodes["bar"] = {"AXRole": "AXScrollBar", "AXValue": value,
                       "AXMinValue": minimum, "AXMaxValue": maximum}
    return ax


def test_an_already_present_text_written_through_accessibility_is_never_verified():
    ax = StubbornField()
    a_field(ax, value="mundo", selected="")
    events = FakeEvents()

    outcome = deliver(typing_request(), ports(ax, events))

    assert outcome.ok and outcome.is_final and outcome.detail == ACCEPTED
    assert outcome.effect is Effect.UNCHANGED
    result = as_result(outcome, 'type "mundo"')
    assert result is not None and result.status == DONE and not result.verified
    assert result.effect is Effect.UNCHANGED
    assert events.typed == []


def test_an_already_present_text_typed_through_events_is_never_verified():
    ax = FakeAX()
    a_field(ax, value="mundo", selected="")
    ax.refusals["AXSelectedText"] = -25205
    events = FakeEvents()

    outcome = deliver(typing_request(), ports(ax, events))

    assert outcome.ok and outcome.is_final and outcome.detail == ACCEPTED
    assert outcome.effect is Effect.UNCHANGED
    assert events.typed == [("mundo", NOTES.pid)]
    assert not as_result(outcome, 'type "mundo"').verified


def test_replacing_a_selection_with_the_same_text_and_no_change_is_not_verified():
    ax = FakeAX()
    a_field(ax, value="mundo", selected="mundo")

    outcome = deliver(typing_request(), ports(ax))

    assert outcome.ok and outcome.is_final and outcome.detail == ACCEPTED
    assert outcome.effect is Effect.UNCHANGED
    result = as_result(outcome, 'type "mundo"')
    assert result is not None and result.status == DONE and not result.verified
    assert result.effect is Effect.UNCHANGED


def test_replacing_the_whole_value_with_the_same_text_and_no_change_is_not_verified():
    ax = FakeAX()
    a_field(ax, value="mundo", selected="mundo")
    ax.refusals["AXSelectedText"] = -25205

    outcome = deliver(typing_request(), ports(ax))

    assert outcome.via == "ax-value" and outcome.effect is Effect.UNCHANGED
    assert outcome.detail == ACCEPTED and not as_result(outcome, 'type "mundo"').verified


def test_typing_at_a_utf16_caret_after_an_emoji_is_verified():
    ax = RangeAX()
    a_field(ax, value="hola 😀 mundo", selected="")
    ax.nodes["f"]["AXSelectedTextRange"] = (7, 0)

    outcome = deliver(typing_request(), ports(ax))

    assert outcome.effect is Effect.VERIFIED
    assert ax.nodes["f"]["AXValue"] == "hola 😀mundo mundo"


def test_partial_text_typed_through_events_is_partial_and_never_verified():
    ax = FakeAX()
    a_field(ax, value="hola", selected="")
    ax.refusals["AXSelectedText"] = -25205
    events = FakeEvents()
    events.on_type = lambda: ax.nodes["f"].update(AXValue="holamun")

    outcome = deliver(typing_request(), ports(ax, events))

    assert not outcome.ok and outcome.is_final and "partial" in outcome.detail
    assert outcome.effect is Effect.PARTIAL and not as_result(outcome, "type").verified
    assert events.typed == [("mundo", NOTES.pid)]


def test_partial_text_written_through_accessibility_is_partial_and_not_retried():
    ax = StubbornField()
    a_field(ax, value="hola", selected="")

    def write(handle, name, value):
        ax.sets.append((handle, name, value))
        if name == "AXSelectedText":
            ax.nodes["f"]["AXValue"] = "holamun"
        return 0

    ax.set_attr = write
    events = FakeEvents()

    outcome = deliver(typing_request(), ports(ax, events))

    assert outcome.effect is Effect.PARTIAL and events.typed == []


def test_an_unreadable_target_after_pid_typing_is_uncertain_and_never_verified():
    ax = FakeAX()
    a_field(ax, value="hola", selected="")
    ax.refusals["AXSelectedText"] = -25205
    events = FakeEvents()
    events.on_type = lambda: ax.nodes.pop("f")

    outcome = deliver(typing_request(), ports(ax, events))

    assert outcome.ok and outcome.is_final and outcome.detail == ACCEPTED
    assert outcome.effect is Effect.UNCERTAIN
    assert events.typed == [("mundo", NOTES.pid)]


def test_a_target_with_no_readable_value_is_uncertain_and_not_verified():
    ax = FakeAX()
    ax.nodes["f"] = {"AXRole": "AXTextField"}
    events = FakeEvents()

    outcome = deliver(typing_request(), ports(ax, events))

    assert outcome.effect is Effect.UNCERTAIN and not as_result(outcome, "type").verified
    assert events.typed == [("mundo", NOTES.pid)]


def test_a_stale_target_is_rejected_before_accessibility_writes_the_text():
    ax = FakeAX()
    ax.nodes["f"] = {"AXValue": "hola"}
    events = FakeEvents()

    outcome = deliver(typing_request(), ports(ax, events))

    assert not outcome.ok and outcome.is_final and outcome.target_gone
    assert outcome.detail == TARGET_GONE and outcome.effect is Effect.REJECTED
    assert ax.sets == [] and events.typed == []


def test_a_pid_typing_that_reports_no_send_is_terminal_and_not_verified():
    ax = FakeAX()
    a_field(ax, value="hola", selected="")
    ax.refusals["AXSelectedText"] = -25205
    events = RefusingEvents()

    outcome = deliver(typing_request(), ports(ax, events))

    assert not outcome.ok and outcome.is_final and not outcome.verified
    assert events.typed == [("mundo", NOTES.pid)]


def test_a_stop_while_typing_is_stopped_and_never_verified():
    ax = StubbornField()
    a_field(ax, value="hola", selected="")
    reader = StoppingReader()
    port = Ports(ax, reader, FakeEvents(), lambda: reader.stopped)

    outcome = deliver(typing_request(), port)

    assert outcome.is_stopped and outcome.effect is Effect.STOPPED and not outcome.ok
    result = as_result(outcome, "type")
    assert result is not None and result.status == STOPPED and not result.verified


def test_a_verified_press_propagates_its_effect_to_the_result():
    ax = FakeAX()
    a_button(ax)
    ax.AS.actions["b"] = ["AXPress"]
    ax.AS.effect = lambda handle, action: ax.nodes["b"].update(AXTitle="Listo")

    outcome = deliver(press_request(), ports(ax))

    assert outcome.effect is Effect.VERIFIED
    result = as_result(outcome, "press #1")
    assert result is not None and result.status == DONE and result.verified


def test_an_accepted_press_propagates_uncertain_and_is_not_verified():
    ax = FakeAX()
    a_button(ax)
    ax.AS.actions["b"] = ["AXPress"]

    outcome = deliver(press_request(), ports(ax, FakeEvents()))

    assert outcome.effect is Effect.UNCERTAIN
    result = as_result(outcome, "press #1")
    assert result is not None and result.status == DONE and not result.verified
    assert result.effect is Effect.UNCERTAIN


def test_key_combo_effects_reach_the_result():
    ax = FakeAX()
    a_button(ax)
    events = FakeEvents()
    events.on_press = lambda combo: ax.nodes["b"].update(AXTitle="Listo")
    verified = deliver(Request(target=NOTES, operation=KEY, handle="b", combo="cmd+s"), ports(ax, events))
    accepted = deliver(key_request("cmd+s"), ports(FakeAX(), FakeEvents()))

    assert verified.effect is Effect.VERIFIED and as_result(verified, "key").verified
    assert accepted.effect is Effect.UNCERTAIN and not as_result(accepted, "key").verified


def test_refused_and_stopped_deliveries_propagate_their_effect():
    refused = deliver(key_request("cmd+space"), ports(FakeAX(), FakeEvents()))
    stopped = stopped_delivery("none")

    refused_result = as_result(refused, "key cmd+space")
    stopped_result = as_result(stopped, "key cmd+s")

    assert refused.effect is Effect.REJECTED and refused_result.status == FAILED
    assert refused_result.effect is Effect.REJECTED and not refused_result.verified
    assert stopped.effect is Effect.STOPPED and stopped_result.status == STOPPED
    assert stopped_result.effect is Effect.STOPPED and not stopped_result.verified


def test_scroll_effects_are_verified_unchanged_and_uncertain():
    moved_ax = readable_bar(0.5)
    moved = FakeEvents()
    moved.on_press = lambda combo: moved_ax.nodes["bar"].update(AXValue=0.25)
    verified = deliver(scroll_request("down"), ports(moved_ax, moved))

    same_ax = readable_bar(0.5)
    unchanged = deliver(scroll_request("down"), ports(same_ax, FakeEvents()))

    edge_ax = readable_bar(0.0)
    edge = deliver(scroll_request("up"), ports(edge_ax, FakeEvents()))

    unreadable = deliver(scroll_request("down"), ports(FakeAX(), FakeEvents()))

    assert verified.effect is Effect.VERIFIED and as_result(verified, "scroll").verified
    assert unchanged.effect is Effect.UNCHANGED and unchanged.detail == PAGE_DID_NOT_MOVE
    assert not as_result(unchanged, "scroll").verified
    assert edge.ok and edge.effect is Effect.UNCHANGED and not as_result(edge, "scroll").verified
    assert unreadable.effect is Effect.UNCERTAIN and unreadable.detail == SCROLL_UNCONFIRMED
    assert not as_result(unreadable, "scroll").verified


def test_result_and_delivery_keep_their_positional_fields_with_an_explicit_effect():
    result = Result("done", "type", "detail", None, None, 1.0, "label", "app", "target", True)
    verified = Result("done", "type", effect=Effect.VERIFIED)
    delivery = Delivery("ax-press", True, "", False, False, False)

    assert result.detail == "detail" and result.new_tab and not result.verified
    assert verified.verified and verified.effect is Effect.VERIFIED
    assert delivery.effect is Effect.UNCERTAIN


def test_empty_or_claimed_success_without_evidence_cannot_verify_a_delivery() -> None:
    for detail in ("", "read back"):
        receipt = as_result(Delivery("ax-press", True, detail), "press #1")
        assert receipt is not None and not receipt.verified
    assert not Result(FAILED, "press #1", effect=Effect.VERIFIED).verified
