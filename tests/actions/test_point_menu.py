"""A menu a secondary click at a point shows (`menu #N x y`) is read like an element's own menu.

Every test uses fakes: the accessibility tree is a dictionary whose children come back the way a
host hands them over (walkable and countable, not a list), the pointer and the keys are recorded,
and no menu, document or window of this machine is touched.
"""
import pytest

from runtime import axtree, keys
from runtime.actions import parse_line
from runtime.axtree import Element, Snapshot
from runtime.executor import DONE, FAILED, STOPPED, Executor
from runtime.safety import AllowAll, StopFlag


class HostArray:
    """Children as a host hands them over: they can be walked and counted, and are not a list."""

    def __init__(self, items):
        self._items = list(items)

    def __iter__(self):
        return iter(self._items)

    def __len__(self):
        return len(self._items)


class HostValue:
    """A frame as a host hands it over raw: an opaque value, read only through `attr`."""


class FakeAS:
    def __init__(self, ax):
        self.ax = ax
        self.performed = []

    def AXUIElementCopyActionNames(self, handle, _):
        return 0, list(self.ax.nodes.get(handle, {}).get("actions", ()))

    def AXUIElementPerformAction(self, handle, name):
        self.performed.append((handle, name))
        return 0


class FakeAX:
    def __init__(self, nodes):
        self.nodes = nodes
        self.AS = FakeAS(self)
        self.hit = None

    def attr_raw(self, handle, name):
        value = self.nodes.get(handle, {}).get(name)
        if name == "AXChildren" and value is not None:
            return HostArray(value)
        if name == "AXFrame" and value is not None:
            return HostValue()
        return value

    def attr(self, handle, name):
        return self.nodes.get(handle, {}).get(name)

    def attrs(self, handle, names):
        node = self.nodes.get(handle, {})
        return {name: node[name] for name in names if name in node}

    def app_element(self, pid):
        return f"app{pid}"

    def element_at(self, pid, x, y):
        return self.hit


class FakeReader:
    def __init__(self, nodes):
        self.ax = FakeAX(nodes)

    def front(self):
        return {"name": "App", "bundle_id": "com.example.app", "pid": 7}


class Hands:
    def __init__(self):
        self.clicks, self.presses = [], []

    def click(self, x, y, count=1, should_stop=None, button="left", settle_s=0.04):
        self.clicks.append((x, y, button))
        return True

    def press(self, combo, should_stop=None):
        self.presses.append(combo)
        return True

    def glide_to(self, x, y, ms=180, should_stop=None):
        return True


@pytest.fixture
def hands(monkeypatch):
    h = Hands()
    monkeypatch.setattr(keys, "press", h.press)
    monkeypatch.setattr("runtime.executor.time.sleep", lambda s: None)
    monkeypatch.setattr("runtime.executor.MENU_WAIT_S", 0.0)
    axtree.forget_context_menu()
    yield h
    axtree.forget_context_menu()


def snap(*elements):
    return Snapshot(app={"name": "App", "bundle_id": "com.example.app", "pid": 7}, elements=list(elements))


def item(title, **kw):
    return {"AXRole": "AXMenuItem", "AXTitle": title, **kw}


def row(nodes):
    nodes.update({"row": {"AXRole": "AXRow", "AXTitle": "informe.txt", "AXParent": "win"},
                  "win": {"AXRole": "AXWindow"}})
    return Element(id=1, role="AXRow", kind="row", label="informe.txt",
                   frame=[100.0, 100.0, 300.0, 20.0], handle="row")


def button(nodes):
    nodes.update({"b": {"AXRole": "AXButton", "AXTitle": "Archivo", "AXParent": "win", "actions": ()},
                  "win": {"AXRole": "AXWindow"}})
    return Element(id=1, role="AXButton", kind="button", label="Archivo",
                   frame=[100.0, 100.0, 40.0, 20.0], handle="b")


def menu_under(nodes, owner, titles):
    """A menu of `titles` hanging from `owner`, the way an app shows it."""
    items = [f"i{index}" for index in range(len(titles))]
    nodes[owner] = {**nodes.get(owner, {}), "AXChildren": ["m"]}
    nodes["m"] = {"AXRole": "AXMenu", "AXChildren": items}
    for handle, title in zip(items, titles):
        nodes[handle] = item(title)


# ---- a menu a point click shows ---------------------------------------------------------------

def test_a_point_menu_is_noted_when_the_app_holds_it(hands):
    nodes = {}
    el = row(nodes)
    menu_under(nodes, "app7", ["Comprimir"])
    reader = FakeReader(nodes)

    r = Executor(reader, AllowAll(), input_device=hands).run(parse_line("menu #1 150 10"), snap(el), "es")

    assert r.status == DONE and r.detail == "its menu is open" and r.fallback == "pixel"
    assert hands.clicks == [(250.0, 110.0, "right")]
    assert axtree._CONTEXT == {"owner": "app7"}


def test_the_items_of_a_point_opened_menu_are_the_next_turns_lines(hands):
    nodes = {}
    el = row(nodes)
    menu_under(nodes, "app7", ["Comprimir", "Renombrar"])
    reader = FakeReader(nodes)

    Executor(reader, AllowAll(), input_device=hands).run(parse_line("menu #1 150 10"), snap(el), "es")

    assert [(path[0], handle) for path, handle, *_ in axtree._context_items(reader)] == [
        ("Comprimir", "i0"), ("Renombrar", "i1")]


def test_a_point_menu_is_noted_when_the_keyboard_element_holds_it(hands):
    nodes = {}
    el = row(nodes)
    menu_under(nodes, "list", ["Duplicar"])
    nodes["app7"] = {"AXRole": "AXApplication", "AXChildren": [], "AXFocusedUIElement": "list"}
    reader = FakeReader(nodes)

    r = Executor(reader, AllowAll(), input_device=hands).run(parse_line("menu #1 10 10"), snap(el), "es")

    assert r.status == DONE and axtree._CONTEXT == {"owner": "list"}


def test_a_point_menu_that_cannot_be_read_is_closed_and_points_at_the_menu_bar(hands):
    nodes = {}
    el = row(nodes)
    reader = FakeReader(nodes)

    r = Executor(reader, AllowAll(), input_device=hands).run(parse_line("menu #1 150 10"), snap(el), "es")

    assert r.status == FAILED and "menu bar" in r.detail
    assert hands.clicks == [(250.0, 110.0, "right")]
    assert hands.presses == ["escape"]
    assert not axtree._CONTEXT


def test_a_stopped_point_menu_touches_nothing(hands):
    nodes = {}
    el = row(nodes)
    stop = StopFlag()
    stop.set()
    reader = FakeReader(nodes)

    r = Executor(reader, AllowAll(), stop, input_device=hands).run(parse_line("menu #1 150 10"), snap(el), "es")

    assert r.status == STOPPED and hands.clicks == [] and not axtree._CONTEXT


# ---- one path for the element form too --------------------------------------------------------

def test_an_element_menu_the_app_holds_is_read_through_the_same_path(hands):
    nodes = {}
    el = button(nodes)
    menu_under(nodes, "app7", ["Comprimir"])
    reader = FakeReader(nodes)
    reader.ax.hit = "b"

    r = Executor(reader, AllowAll(), input_device=hands).run(parse_line("menu #1"), snap(el), "es")

    assert r.status == DONE and r.fallback == "pixel"
    assert hands.clicks == [(120.0, 110.0, "right")]
    assert axtree._CONTEXT == {"owner": "app7"}


def test_an_element_menu_that_cannot_be_read_is_closed_and_points_at_the_menu_bar(hands):
    nodes = {}
    el = button(nodes)
    reader = FakeReader(nodes)
    reader.ax.hit = "b"

    r = Executor(reader, AllowAll(), input_device=hands).run(parse_line("menu #1"), snap(el), "es")

    assert r.status == FAILED and "menu bar" in r.detail and hands.presses == ["escape"]
