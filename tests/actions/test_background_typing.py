"""Text inserted inside the target process: at the caret, then the whole value, then the process.

The whole value is only replaced when the selection covers it, so a field behind is never
overwritten by accident. Every test uses a fake accessibility layer and a fake event bridge.
"""
from runtime.background import Delivery, deliver

from .background_fakes import FakeAX, FakeEvents, a_field, ports, typing_request


def test_text_is_inserted_at_the_caret_through_accessibility():
    ax = FakeAX()
    a_field(ax, value="hola")

    outcome = deliver(typing_request(), ports(ax))

    assert outcome == Delivery("ax-insert", True)
    assert ("f", "AXSelectedText", "mundo") in ax.sets
    assert ax.nodes["f"]["AXValue"] == "holamundo"


def test_a_field_with_no_settable_caret_takes_the_whole_value_it_selected():
    ax = FakeAX()
    a_field(ax, value="hola", selected="hola")
    ax.refusals["AXSelectedText"] = -25205

    outcome = deliver(typing_request(), ports(ax))

    assert outcome == Delivery("ax-value", True)
    assert ax.nodes["f"]["AXValue"] == "mundo"


def test_a_whole_value_is_not_replaced_when_the_selection_does_not_cover_it():
    ax = FakeAX()
    a_field(ax, value="texto", selected="")
    ax.refusals["AXSelectedText"] = -25205

    outcome = deliver(typing_request(), ports(ax))

    assert not outcome.ok
    assert not [change for change in ax.sets if change[1] == "AXValue"]
    assert ax.nodes["f"]["AXValue"] == "texto"


def test_text_falls_to_process_events_when_no_attribute_is_settable():
    ax = FakeAX()
    a_field(ax, value="texto", selected="")
    ax.refusals["AXSelectedText"] = -25205
    ax.refusals["AXValue"] = -25205
    events = FakeEvents()
    events.on_type = lambda: ax.nodes["f"].update(AXValue=ax.nodes["f"]["AXValue"] + "mundo")

    outcome = deliver(typing_request(), ports(ax, events))

    assert outcome == Delivery("pid-events", True)
    assert events.typed == [("mundo", 41)]
