"""Key combos and the shortcuts the system owns, behind a target process.

A shortcut the system acts on is refused before anything is posted, so the planner replans. Every
test uses a fake event bridge: nothing of this Mac is posted to.
"""
from types import SimpleNamespace

import pytest

from runtime.background import Delivery, deliver, target_of
from runtime.background import refusals

from .background_fakes import FakeAX, FakeEvents, key_request, ports


def test_a_key_combo_the_system_does_not_own_goes_to_the_process():
    events = FakeEvents()

    outcome = deliver(key_request("cmd+s"), ports(FakeAX(), events))

    assert outcome == Delivery("pid-events", True)
    assert events.keys == [("cmd+s", 41)]


@pytest.mark.parametrize("combo", ["cmd+space", "cmd+tab", "cmd+shift+q", "cmd+shift+5"])
def test_a_system_shortcut_is_refused_and_never_posted_to_the_process(combo):
    events = FakeEvents()

    outcome = deliver(key_request(combo), ports(FakeAX(), events))

    assert outcome == Delivery("refused", False, refusals.REFUSAL_DETAIL)
    assert events.keys == []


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
