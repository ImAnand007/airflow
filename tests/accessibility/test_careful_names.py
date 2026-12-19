"""A page's elements are asked for their name only when they are on screen.

Found live (17 Dec 2026): asking Safari for the title of a link scrolled out of view, around an
image that had not loaded yet, crashed the page's process and the tab was replaced by an error.
"""
from runtime import axtree


class FakeAX:
    """A tiny tree: a window with a scroll area holding a page of two links and a text."""

    def __init__(self):
        self.asked: list[tuple[str, tuple]] = []
        self.calls = 0
        self.nodes = {
            "win": {"AXRole": "AXWindow", "AXFrame": [0, 0, 1000, 800], "AXTitle": "W", "AXChildren": ["scroll", "button"]},
            "button": {"AXRole": "AXButton", "AXFrame": [10, 10, 40, 20], "AXTitle": "Back"},
            "scroll": {"AXRole": "AXScrollArea", "AXFrame": [0, 50, 1000, 750], "AXChildren": ["web"]},
            "web": {"AXRole": "AXWebArea", "AXFrame": [0, 50, 1000, 5000], "AXChildren": ["near", "text", "far"]},
            "near": {"AXRole": "AXLink", "AXFrame": [10, 100, 200, 20], "AXTitle": "Near link"},
            "text": {"AXRole": "AXStaticText", "AXFrame": [10, 140, 200, 20], "AXValue": "Some words", "AXTitle": "never read"},
            "far": {"AXRole": "AXLink", "AXFrame": [10, 3000, 200, 150], "AXTitle": "CRASH", "AXChildren": ["far text"]},
            "far text": {"AXRole": "AXStaticText", "AXFrame": [10, 3000, 200, 20], "AXValue": "Far link", "AXTitle": "CRASH"},
        }

    def attrs(self, el, names):
        self.calls += 1
        self.asked.append((el, tuple(names)))
        return {n: self.nodes[el].get(n) for n in names}


def _walk(ax):
    from vendor.opendive.mac.walk import Limits
    return axtree._walk_window(ax, "win", Limits(max_nodes=100, budget_s=5.0))


def _names_asked(ax, el):
    return {n for who, names in ax.asked if who == el for n in names if n in axtree.NAMING}


def _find(tree, role, value_key, value):
    stack = [tree]
    while stack:
        n = stack.pop()
        if n.get("role") == role and n.get(value_key) == value:
            return n
        stack.extend(n.get("children") or [])
    return None


def test_what_is_out_of_view_in_a_page_is_never_asked_for_its_name():
    ax = FakeAX()
    tree, _ = _walk(ax)
    assert _names_asked(ax, "far") == set()
    assert _names_asked(ax, "far text") == set()
    far = next(n for n in _iter(tree) if n.get("role") == "AXLink" and n.get("offscreen"))
    assert "title" not in far                               # known to be there, by its text below
    assert _find(tree, "AXStaticText", "value", "Far link") is not None


def test_what_is_on_screen_keeps_its_name_and_texts_cost_one_call():
    ax = FakeAX()
    tree, _ = _walk(ax)
    assert _find(tree, "AXLink", "title", "Near link") is not None
    assert _names_asked(ax, "text") == set()                # a text is its value
    assert sum(1 for who, _ in ax.asked if who == "text") == 1
    assert sum(1 for who, _ in ax.asked if who == "near") == 2


def test_outside_a_page_everything_is_read_in_one_call_as_before():
    ax = FakeAX()
    tree, _ = _walk(ax)
    assert sum(1 for who, _ in ax.asked if who == "button") == 1
    assert _names_asked(ax, "button") == set(axtree.NAMING)
    assert _find(tree, "AXButton", "title", "Back") is not None


def _iter(tree):
    stack = [tree]
    while stack:
        n = stack.pop()
        yield n
        stack.extend(n.get("children") or [])
