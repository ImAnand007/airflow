import pytest

from runtime.context import MAX_TRAVERSAL_NODES, front_url

CHROME = {"name": "Google Chrome", "bundle_id": "com.google.Chrome", "pid": 61,
          "path": "/Applications/Google Chrome.app"}
PAGE_URL = "https://example.com/article"


class WebAddress:
    def __init__(self, text: str) -> None:
        self.text = text

    def absoluteString(self) -> str:
        return self.text


class BrokenAddress:
    def absoluteString(self) -> str:
        raise RuntimeError("address unavailable")


class FakeAX:
    def __init__(self, nodes: dict, document: object = None, *, focused: bool = True) -> None:
        self.nodes = nodes
        self.document = document
        self.focused = focused
        self.reads: list[object] = []

    def app_element(self, pid: int) -> str:
        return "app"

    def attr_raw(self, handle: object, name: str) -> object:
        if name == "AXFocusedWindow":
            return "window" if self.focused else None
        if name == "AXMainWindow":
            return "window"
        return None

    def attr(self, handle: object, name: str) -> object:
        return self.document if name == "AXDocument" else None

    def attrs(self, handle: object, names: object) -> object:
        self.reads.append(handle)
        return self.nodes.get(handle, {})


class FakeReader:
    def __init__(self, ax: FakeAX, bundle_id: str = CHROME["bundle_id"]) -> None:
        self.ax = ax
        self.app = {**CHROME, "bundle_id": bundle_id}

    def front(self) -> dict:
        return dict(self.app)


def page(url: object = None, *children: str) -> dict:
    node: dict[str, object] = {"AXRole": "AXWebArea"}
    if url is not None:
        node["AXURL"] = url
    if children:
        node["AXChildren"] = list(children)
    return node


def chrome_nodes(*children: str) -> dict:
    return {"window": {"AXRole": "AXWindow", "AXChildren": list(children)}}


def single_page(address: object) -> dict:
    nodes = chrome_nodes("page")
    nodes["page"] = page(address)
    return nodes


def front_url_for(nodes: dict, document: object = None) -> str | None:
    return front_url(FakeReader(FakeAX(nodes, document)))


def test_front_url_finds_the_page_after_more_than_twenty_five_chrome_children() -> None:
    toolbars = [f"toolbar{index}" for index in range(30)]
    nodes = chrome_nodes(*toolbars, "page")
    for name in toolbars:
        nodes[name] = {"AXRole": "AXButton"}
    nodes["page"] = page(PAGE_URL)

    assert front_url_for(nodes) == PAGE_URL


def test_front_url_reaches_the_page_through_deep_wide_groups() -> None:
    outer = [f"group{index}" for index in range(30)]
    inner = [f"item{index}" for index in range(30)]
    nodes = chrome_nodes(*outer)
    for name in outer:
        nodes[name] = {"AXRole": "AXGroup", "AXChildren": inner if name == outer[-1] else []}
    for name in inner:
        nodes[name] = {"AXRole": "AXGroup", "AXChildren": ["page"] if name == inner[-1] else []}
    nodes["page"] = page(PAGE_URL)

    assert front_url_for(nodes) == PAGE_URL


def test_front_url_prefers_an_nsurl_like_document_over_the_web_area() -> None:
    nodes = single_page("https://other.example/")

    assert front_url_for(nodes, WebAddress(PAGE_URL)) == PAGE_URL


def test_front_url_falls_back_from_an_unverified_document_to_the_web_area() -> None:
    nodes = single_page(PAGE_URL)

    assert front_url_for(nodes, "https://") == PAGE_URL


def test_front_url_reads_an_nsurl_like_web_area_address() -> None:
    nodes = single_page(WebAddress(PAGE_URL))

    assert front_url_for(nodes) == PAGE_URL


def test_front_url_does_not_use_a_nested_frame_for_an_unreadable_outer_page() -> None:
    nodes = chrome_nodes("outer")
    nodes["outer"] = page(None, "inner")
    nodes["inner"] = page("https://frame.example/")

    assert front_url_for(nodes) is None


def test_front_url_uses_the_outer_page_address_and_not_a_nested_frame() -> None:
    nodes = chrome_nodes("outer")
    nodes["outer"] = page(PAGE_URL, "inner")
    nodes["inner"] = page("https://frame.example/")

    assert front_url_for(nodes) == PAGE_URL


def test_front_url_rejects_another_web_view_when_the_page_has_no_address() -> None:
    nodes = chrome_nodes("page", "panel")
    nodes["page"] = page()
    nodes["panel"] = page("https://panel.example/")

    assert front_url_for(nodes) is None


def test_front_url_rejects_ambiguous_outer_web_areas() -> None:
    nodes = chrome_nodes("first", "second")
    nodes["first"] = page("https://first.example/")
    nodes["second"] = page("https://second.example/")

    assert front_url_for(nodes) is None


@pytest.mark.parametrize("role", ["AXTextField", "AXComboBox"])
def test_front_url_ignores_a_url_typed_in_the_address_bar(role: str) -> None:
    nodes = chrome_nodes("address")
    nodes["address"] = {"AXRole": role, "AXValue": "https://typed.example/",
                        "AXURL": "https://typed.example/"}

    assert front_url_for(nodes) is None


@pytest.mark.parametrize("address", [
    "https://", "http:no-host", "javascript:alert(1)", "https://exa mple.com/",
    "https://example.com:99999/", "https://example.com/\nnext", ["https://example.com/"],
    {"url": "https://example.com/"}, 42,
])
def test_front_url_fails_closed_on_a_malformed_web_area_address(address: object) -> None:
    assert front_url_for(single_page(address)) is None


def test_front_url_fails_closed_when_a_web_area_address_cannot_be_read() -> None:
    assert front_url_for(single_page(BrokenAddress())) is None


def test_front_url_fails_closed_when_children_are_malformed() -> None:
    nodes = chrome_nodes("bad")
    nodes["bad"] = {"AXRole": "AXGroup", "AXChildren": "not-a-list"}

    assert front_url_for(nodes) is None


def test_front_url_stops_within_the_node_budget() -> None:
    nodes = chrome_nodes("node0")
    for index in range(MAX_TRAVERSAL_NODES + 5):
        following = f"node{index + 1}" if index < MAX_TRAVERSAL_NODES + 4 else "page"
        nodes[f"node{index}"] = {"AXRole": "AXGroup", "AXChildren": [following]}
    nodes["page"] = page(PAGE_URL)
    ax = FakeAX(nodes)

    assert front_url(FakeReader(ax)) is None
    assert len(ax.reads) <= MAX_TRAVERSAL_NODES


def test_front_url_returns_none_for_a_non_browser() -> None:
    nodes = single_page(PAGE_URL)
    ax = FakeAX(nodes)

    assert front_url(FakeReader(ax, bundle_id="com.apple.Notes")) is None
    assert ax.reads == []
