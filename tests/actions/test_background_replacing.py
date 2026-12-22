from __future__ import annotations

from dataclasses import replace

import pytest

from runtime import target as command_target
from runtime.actions import parse_line
from runtime.background import Delivery, deliver
from runtime.background.schema import Request
from runtime.effects import Effect
from runtime.executor import DONE
from runtime.safety import AllowAll
from runtime.snapshot import Element, Snapshot
from tests.support.namefakes import FINDER, MUSIC, FakeReader, Quiet

from .background_fakes import FakeAX, FakeEvents, a_field, ports, typing_request

NOT_SETTABLE = -25205


class SelectingAX(FakeAX):
    """A field that shows a selected range as its selected text and leaves the caret after an insertion, as an app does."""

    front_pid = 0

    def set_attr(self, handle: object, name: str, value: object) -> int:
        answer = super().set_attr(handle, name, value)
        node = self.nodes[handle]
        if name == "AXSelectedTextRange" and answer == 0:
            node["AXSelectedText"] = node["AXValue"][value[0]:value[0] + value[1]]
        if name == "AXSelectedText" and answer == 0:
            node.update(AXSelectedText="", AXSelectedTextRange=(len(node["AXValue"]), 0))

        return answer


def replacing() -> Request:
    return replace(typing_request(), replaces_value=True)


def field_holding(value: str, *refused: str) -> SelectingAX:
    ax = SelectingAX()
    a_field(ax, value=value, selected="")
    ax.refusals.update(dict.fromkeys(refused, NOT_SETTABLE))

    return ax


@pytest.mark.parametrize(("refused", "via"), [
    ((), "ax-insert"),
    (("AXSelectedTextRange",), "ax-value"),
    (("AXSelectedText",), "ax-value"),
])
def test_a_text_that_takes_the_place_of_a_value_leaves_none_of_it(refused: tuple[str, ...], via: str) -> None:
    ax = field_holding("hola", *refused)

    outcome = deliver(replacing(), ports(ax))

    assert outcome == Delivery(via, True, effect=Effect.VERIFIED)
    assert ax.nodes["f"]["AXValue"] == "mundo"


def test_a_field_that_only_takes_keys_is_selected_whole_before_it_is_typed_into() -> None:
    ax = field_holding("hola", "AXSelectedTextRange", "AXSelectedText", "AXValue")
    events = FakeEvents()
    events.on_type = lambda: ax.nodes["f"].update(AXValue="mundo")

    outcome = deliver(replacing(), ports(ax, events))

    assert outcome == Delivery("pid-events", True, effect=Effect.VERIFIED)
    assert events.keys == [("cmd+a", 41)] and events.typed == [("mundo", 41)]


@pytest.mark.parametrize(("line", "left"), [('type #1 "mundo"', "mundo"), ('type "mundo"', "holamundo")])
def test_a_named_field_of_a_window_behind_is_replaced_and_a_bare_text_goes_to_the_caret(
        monkeypatch: pytest.MonkeyPatch, line: str, left: str) -> None:
    monkeypatch.setattr(command_target, "is_enabled", lambda: True)
    reader = FakeReader()
    reader.ax = field_holding("hola")
    reader.ax.front_pid = FINDER["pid"]
    app = reader.ax.app_element(FINDER["pid"])
    reader.ax.nodes[app] = {"AXFocusedWindow": "win", "AXMainWindow": "win", "AXFocusedUIElement": "f"}
    reader.ax.nodes["win"] = {"AXRole": "AXWindow", "AXWindowNumber": 7}
    reader.ax.nodes["f"].update(AXTitle="Name", AXWindow="win", AXFocused=True)
    command_target.clear()
    assert command_target.pin_window(reader) is not None
    reader.ax.front_pid = MUSIC["pid"]
    executor = Quiet(reader, AllowAll())
    executor.pid_events = FakeEvents()
    field = Element(1, "AXTextField", "textfield", "Name", value="hola", handle="f", focused=True)

    result = executor.run(parse_line(line), Snapshot(app=dict(FINDER), elements=[field]), "en")
    command_target.clear()

    assert result.status == DONE and reader.ax.nodes["f"]["AXValue"] == left
