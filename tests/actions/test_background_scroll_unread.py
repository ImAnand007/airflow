from runtime.background import deliver
from runtime.background.scroll import SCROLL_UNCONFIRMED

from .background_fakes import FakeAX, FakeEvents, ports, scroll_request


def unreadable_window() -> FakeAX:
    ax = FakeAX()
    ax.nodes["win"] = {"AXRole": "AXWindow", "AXChildren": ["area"]}
    ax.nodes["area"] = {"AXRole": "AXScrollArea", "AXChildren": []}

    return ax


def test_a_page_that_cannot_be_read_first_is_sent_no_key_and_no_wheel() -> None:
    events = FakeEvents()

    outcome = deliver(scroll_request("down"), ports(unreadable_window(), events))

    assert not outcome.ok and outcome.detail == SCROLL_UNCONFIRMED
    assert events.keys == [] and events.wheels == []
