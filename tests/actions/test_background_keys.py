from types import SimpleNamespace

import pytest

from runtime import capabilities
from runtime.background import Delivery, Request, deliver, target_of
from runtime.background import refusals
from runtime.background.press import ACCEPTED
from runtime.effects import Effect

from .background_fakes import (KEY, NOTES, PRESS, TYPING, FakeAX, FakeEvents, a_button, key_request,
                               ports, press_request, typing_request)

ACTION_UNSUPPORTED = -25206


class FailingReadAfterAction(FakeAX):
    def __init__(self):
        super().__init__()
        self.failing = False

    def attr_raw(self, handle, name):
        if self.failing:
            raise RuntimeError("the read-back was lost")
        return super().attr_raw(handle, name)


class FailingAttributesAfterAction(FailingReadAfterAction):
    def attrs(self, handle, names):
        if self.failing:
            raise RuntimeError("the read-back was lost")
        return super().attrs(handle, names)


def test_a_key_combo_the_system_does_not_own_goes_to_the_process():
    events = FakeEvents()

    outcome = deliver(key_request("cmd+s"), ports(FakeAX(), events))

    assert outcome == Delivery("pid-events", True, ACCEPTED)
    assert events.keys == [("cmd+s", 41)]


@pytest.mark.parametrize("combo", ["cmd+space", "cmd+tab", "cmd+shift+q", "cmd+shift+5"])
def test_a_system_shortcut_is_refused_and_never_posted_to_the_process(combo):
    events = FakeEvents()

    outcome = deliver(key_request(combo), ports(FakeAX(), events))

    assert outcome == Delivery("refused", False, refusals.REFUSAL_DETAIL, effect=Effect.REJECTED)
    assert events.keys == []


@pytest.mark.parametrize("combo", [
    "command+tab", "command+space", "Command + Shift + Tab", "cmd+option+esc", "cmd+opt+esc", "cmd+alt+escape",
    "option+command+escape", "control+cmd+q", "command+control+q", "command+shift+q", "command+shift+3", "cmd+cmd+tab",
])
def test_a_system_shortcut_is_refused_by_every_name_of_its_keys(combo):
    events = FakeEvents()

    outcome = deliver(key_request(combo), ports(FakeAX(), events))

    assert outcome == Delivery("refused", False, refusals.REFUSAL_DETAIL, effect=Effect.REJECTED)
    assert events.keys == []


@pytest.mark.parametrize("combo", [
    "command+s", "esc", "escape", "tab", "space", "control+tab", "option+escape", "cmd+escape", "command+q",
    "cmd+option+q", "command+3", "option+space", "cmd+shift+space", "cmd++",
])
def test_a_shortcut_near_one_of_the_system_still_goes_to_the_process(combo):
    events = FakeEvents()

    outcome = deliver(key_request(combo), ports(FakeAX(), events))

    assert outcome == Delivery("pid-events", True, ACCEPTED)
    assert events.keys == [(combo, 41)]


def test_the_shipped_list_names_the_shortcuts_the_system_owns():
    assert refusals.is_system_shortcut("cmd+space")
    assert refusals.is_system_shortcut("cmd+shift+3")
    assert not refusals.is_system_shortcut("cmd+s")


def test_the_process_an_action_acts_on_with_nothing_pinned_is_the_app_in_front():
    record = {"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 41, "path": "/Notes.app"}
    ax = SimpleNamespace(app_element=lambda pid: f"app{pid}",
                         attr_raw=lambda handle, name: "win" if name == "AXFocusedWindow" else None)

    class FrontReader:
        def actual_front(self):
            return record

        def pump(self, seconds: float = 0.05) -> None:
            return None

    reader = FrontReader()
    reader.ax = ax
    target = target_of(reader)

    assert target is not None and target.pid == 41 and target.bundle_id == "com.apple.Notes"


def test_a_click_whose_read_back_raises_is_not_verified_and_is_not_posted_twice():
    ax = FailingReadAfterAction()
    a_button(ax)
    ax.AS.actions["b"] = ["AXPress"]
    ax.AS.problem = ACTION_UNSUPPORTED
    events = FakeEvents()
    events.on_click = lambda: setattr(ax, "failing", True)

    outcome = deliver(press_request(), ports(ax, events))

    assert outcome.ok and outcome.is_final and outcome.detail == ACCEPTED
    assert events.clicks == [(120.0, 110.0, NOTES.pid)]


def test_a_key_combo_whose_read_back_raises_is_accepted_and_is_not_sent_twice():
    ax = FailingAttributesAfterAction()
    a_button(ax)
    events = FakeEvents()
    events.on_press = lambda combo: setattr(ax, "failing", True)
    request = Request(target=NOTES, operation=KEY, handle="b", combo="cmd+s")

    outcome = deliver(request, ports(ax, events))

    assert outcome.ok and outcome.is_final and outcome.detail == ACCEPTED
    assert events.keys == [("cmd+s", NOTES.pid)]


def test_typing_whose_read_back_raises_is_not_verified_and_is_not_typed_twice():
    ax = FailingReadAfterAction()
    ax.nodes["f"] = {"AXRole": "AXTextField", "AXValue": "hola"}
    events = FakeEvents()
    events.on_type = lambda: setattr(ax, "failing", True)
    capabilities.mark_unverified(NOTES.bundle_id, TYPING, "ax-insert")

    outcome = deliver(typing_request(), ports(ax, events))

    assert outcome.ok and outcome.is_final and outcome.detail == ACCEPTED
    assert events.typed == [("mundo", NOTES.pid)]


def test_a_click_whose_target_cannot_be_read_is_refused_before_it_is_posted():
    ax = FailingReadAfterAction()
    a_button(ax)
    ax.failing = True
    events = FakeEvents()
    capabilities.mark_unverified(NOTES.bundle_id, PRESS, "ax-press")

    outcome = deliver(press_request(), ports(ax, events))

    assert not outcome.ok and outcome.is_final and outcome.target_gone
    assert events.clicks == []
