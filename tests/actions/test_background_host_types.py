from runtime.background import deliver, verify
from runtime.background.press import INVALID_ELEMENT

from .background_fakes import FakeAX, FakeEvents, ports, press_request

RAW_ONLY = ("AXChildren", "AXFrame")
GONE = "the element is gone"


class HostArray:
    """An array as a host hands it over: it can be walked and counted, and it is not a list."""

    def __init__(self, items: list) -> None:
        self._items = items

    def __iter__(self):
        return iter(self._items)

    def __len__(self) -> int:
        return len(self._items)


class HostValue:
    """A frame as a host hands it over raw: an opaque value, read only through `attr`."""


class HostAX(FakeAX):
    def attr_raw(self, handle, name):
        value = self.nodes.get(handle, {}).get(name)
        if name == "AXChildren" and value is not None:
            return HostArray(value)
        if name == "AXFrame" and value is not None:
            return HostValue()

        return value


def page(tops: tuple[float, ...], bar: dict | None = None) -> HostAX:
    ax = HostAX()
    rows = [f"row{index}" for index in range(len(tops))]
    ax.nodes["win"] = {"AXRole": "AXWindow", "AXChildren": ["area"]}
    ax.nodes["area"] = {"AXRole": "AXScrollArea", "AXChildren": ["web"]}
    ax.nodes["web"] = {"AXRole": "AXWebArea", "AXChildren": rows}
    for handle, top in zip(rows, tops):
        ax.nodes[handle] = {"AXRole": "AXRow", "AXFrame": [0.0, top, 200.0, 20.0]}
    if bar is not None:
        ax.nodes["area"]["AXVerticalScrollBar"] = "bar"
        ax.nodes["bar"] = {"AXRole": "AXScrollBar", **bar}

    return ax


def test_a_page_is_read_through_the_array_and_frame_types_of_a_host() -> None:
    found = verify.page_position(page((10.0, 50.0, 90.0)), "win")

    assert found is not None and found.tops == (10.0, 50.0, 90.0)


def test_a_page_that_moved_is_seen_through_host_types() -> None:
    before = verify.page_position(page((10.0, 50.0)), "win")
    after = verify.page_position(page((-90.0, -50.0)), "win")

    assert verify.page_moved(before, after)


def test_a_window_signature_counts_the_children_of_a_host_array() -> None:
    assert verify.window_signature(page((10.0,)), "win")[0] == 1


def test_a_bar_with_an_empty_range_is_not_read_as_an_end_of_the_page() -> None:
    found = verify.page_position(page((10.0,), bar={"AXValue": 0.4, "AXMinValue": 0.0, "AXMaxValue": 0.0}), "win")

    assert found is not None and found.position is not None
    assert not verify.at_edge(found.position, "down") and not verify.at_edge(found.position, "up")


def test_a_gone_element_is_never_clicked_at_the_frame_it_had() -> None:
    ax = HostAX()
    ax.nodes["win"] = {"AXRole": "AXWindow"}
    ax.nodes["b"] = {"AXRole": "AXButton", "AXTitle": "Archivo"}
    ax.AS.actions["b"] = ["AXPress"]
    ax.AS.problem = INVALID_ELEMENT
    events = FakeEvents()
    events.on_click = lambda: ax.nodes["b"].update(AXTitle="Listo")

    outcome = deliver(press_request(), ports(ax, events))

    assert not outcome.ok and outcome.is_final and outcome.detail == GONE
    assert outcome.target_gone
    assert events.clicks == []
