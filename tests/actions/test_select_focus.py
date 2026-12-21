"""`select_text #N`: the words are selected only where the next key will act on them.

Every test uses fakes: the accessibility tree is a dictionary whose raw reads hand over the
types a real host hands over, the app answers which of its elements has its keyboard, and no
document, window or key of this machine is touched.
"""
import pytest

from runtime import keys
from runtime.actions import parse_line
from runtime.axtree import Element, Snapshot
from runtime.executor import DONE, FAILED, Executor
from runtime.result import Result
from runtime.safety import AllowAll

APPLICATION = "app7"
WINDOW = "win"
VIEW = "view"
INSIDE = "inside"
WORDS = "palabra importante"
DOCUMENT = "Primera línea. La segunda tiene una palabra importante."


class HostArray:
    """An array as a host hands it over: it can be walked and counted, and it is not a list."""

    def __init__(self, items: list) -> None:
        self._items = items

    def __iter__(self):
        return iter(self._items)

    def __len__(self) -> int:
        return len(self._items)


class HostValue:
    """A frame as a host hands it over raw: opaque, read only through `attr`."""


class HostElement(str):
    """An element as a host hands it over: another one for the same element is equal, not the same."""


class FakeApp:
    """A tree by handle, and the element the app itself says has its keyboard."""

    def __init__(self, focused: str | None) -> None:
        self.nodes: dict = {
            APPLICATION: {"AXRole": "AXApplication", "AXFocusedUIElement": focused},
            WINDOW: {"AXRole": "AXWindow"},
            INSIDE: {"AXRole": "AXTextField", "AXParent": VIEW},
            VIEW: {"AXRole": "AXTextArea", "AXParent": WINDOW, "AXValue": DOCUMENT},
        }
        self.sets: list = []
        self.focus_follows_the_set = True
        self.drops_the_range = False

    def attr_raw(self, handle, name):
        value = self.nodes.get(handle, {}).get(name)
        if name in ("AXChildren", "AXSelectedRows", "AXWindows") and value is not None:
            return HostArray(value)
        if name in ("AXFrame", "AXPosition") and value is not None:
            return HostValue()
        if name in ("AXFocusedUIElement", "AXParent") and value is not None:
            return HostElement(value)

        return value

    def attr(self, handle, name):
        return self.nodes.get(handle, {}).get(name)

    def attrs(self, handle, names):
        node = self.nodes.get(handle, {})
        return {name: node[name] for name in names if name in node}

    def set_attr(self, handle, name, value):
        self.sets.append((handle, name, value))
        node = self.nodes.setdefault(handle, {})
        if name == "AXSelectedTextRange":
            node["AXSelectedText"] = "" if self.drops_the_range else _range_text(node["AXValue"], value)
            return 0
        node[name] = value
        if name == "AXFocused" and value and self.focus_follows_the_set:
            self.nodes[APPLICATION]["AXFocusedUIElement"] = handle

        return 0

    def app_element(self, pid):
        return APPLICATION

    def element_at(self, pid, x, y):
        return None


def _range_text(value: str, span: tuple[int, int]) -> str:
    location, length = span
    units = value.encode("utf-16-le")

    return units[location * 2:(location + length) * 2].decode("utf-16-le")


class FakeReader:
    def __init__(self, app: FakeApp) -> None:
        self.ax = app


class Hands:
    def __init__(self) -> None:
        self.clicks: list = []
        self.presses: list = []

    def click(self, x, y, count=1, should_stop=None, button="left", settle_s=0.04):
        self.clicks.append((x, y, button))
        return True

    def press(self, combo, should_stop=None):
        self.presses.append(combo)
        return True

    def glide_to(self, x, y, ms=180, should_stop=None):
        return True


def snapshot() -> Snapshot:
    element = Element(id=1, role="AXTextArea", kind="textarea", label="",
                      frame=[100.0, 100.0, 400.0, 200.0], handle=VIEW)

    return Snapshot(app={"name": "App", "bundle_id": "com.example.editor", "pid": 7}, elements=[element])


@pytest.fixture
def hands(monkeypatch):
    input_device = Hands()
    monkeypatch.setattr(keys, "press", input_device.press)
    monkeypatch.setattr("runtime.executor.time.sleep", lambda seconds: None)
    monkeypatch.setattr("runtime.executor.TEXT_ARRIVES_S", 0.0)
    monkeypatch.setattr(Executor, "_secure", staticmethod(lambda: False))
    monkeypatch.setattr(Executor, "_text_range", staticmethod(lambda location, length: (location, length)))

    return input_device


def select_words(app: FakeApp, hands: Hands) -> Result:
    return Executor(FakeReader(app), AllowAll(), input_device=hands).run(
        parse_line(f'select_text #1 "{WORDS}"'), snapshot(), "es")


def test_a_view_without_the_keyboard_is_focused_and_the_words_are_selected(hands):
    app = FakeApp(focused=None)
    result = select_words(app, hands)

    assert result.status == DONE and result.detail == "selected"
    assert app.nodes[APPLICATION]["AXFocusedUIElement"] == VIEW
    assert app.nodes[VIEW]["AXSelectedText"] == WORDS
    assert hands.clicks == [] and hands.presses == []


def test_a_view_that_already_has_the_keyboard_is_selected_the_same_way(hands):
    app = FakeApp(focused=VIEW)
    result = select_words(app, hands)

    assert result.status == DONE and app.nodes[VIEW]["AXSelectedText"] == WORDS


def test_a_keyboard_in_a_control_inside_the_view_is_still_that_view(hands):
    app = FakeApp(focused=INSIDE)
    app.focus_follows_the_set = False
    result = select_words(app, hands)

    assert result.status == DONE and app.nodes[VIEW]["AXSelectedText"] == WORDS


def test_a_keyboard_that_did_not_end_in_the_view_is_not_reported_as_selected(hands):
    app = FakeApp(focused=None)
    app.focus_follows_the_set = False
    result = select_words(app, hands)

    assert result.status == FAILED and "keyboard" in result.detail


def test_an_app_that_says_nothing_about_its_keyboard_is_not_reported_as_selected(hands):
    app = FakeApp(focused=None)
    app.focus_follows_the_set = False
    app.nodes.pop(APPLICATION)
    result = select_words(app, hands)

    assert result.status == FAILED and "keyboard" in result.detail


def test_a_range_that_is_lost_after_the_view_is_focused_is_not_reported_as_selected(hands):
    app = FakeApp(focused=None)
    app.drops_the_range = True
    result = select_words(app, hands)

    assert result.status == FAILED and "did not take" in result.detail
