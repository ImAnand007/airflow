"""Text, addresses and selections past the two hundred character cut of the converted read.

The backends here answer the way the Mac does: `attr` cuts every string at two hundred characters
and `attr_raw` returns the whole value, while a selection array is a host array and not a list.
"""
from __future__ import annotations

import pytest

from runtime import picturebudget
from runtime.actions import parse_line
from runtime.axtree import Element, Snapshot
from runtime.background import Delivery, Ports, Request, deliver, verify
from runtime.background.text import read_text_state
from runtime.binding import Binding
from runtime.capabilities import BackgroundOperation
from runtime.effects import Effect
from runtime.executor import DONE, Executor
from runtime.fast import config
from runtime.fileguard import FileGuard
from runtime.safety import AllowAll
from runtime.target import Target

MAX_TEXT = 200
LONG_APP = Target(pid=41, bundle_id="com.example.longtext", path="", name="Notes", window="win")


class HostArray:
    """An array as a host hands it over: walkable and countable, and not a Python list."""

    def __init__(self, items: list) -> None:
        self._items = list(items)

    def __iter__(self):
        return iter(self._items)

    def __len__(self) -> int:
        return len(self._items)

    def __getitem__(self, index: int) -> object:
        return self._items[index]


class HostAX:
    """A backend that answers like the Mac: `attr_raw` whole, `attr` cut at two hundred."""

    def __init__(self, nodes: dict[object, dict]) -> None:
        self.nodes = nodes
        self.sets: list[tuple] = []

    def attr_raw(self, handle: object, name: str) -> object:
        return self.nodes.get(handle, {}).get(name)

    def attr(self, handle: object, name: str) -> object:
        value = self.attr_raw(handle, name)
        return value[:MAX_TEXT] if isinstance(value, str) else value

    def attrs(self, handle: object, names) -> dict:
        node = self.nodes.get(handle, {})
        return {name: node[name] for name in names if name in node}

    def set_attr(self, handle: object, name: str, value: object) -> int:
        self.sets.append((handle, name, value))
        node = self.nodes.setdefault(handle, {})
        if name == "AXSelectedTextRange":
            location, length = value
            units = str(node.get("AXValue") or "").encode("utf-16-le")
            node["AXSelectedText"] = units[location * 2:(location + length) * 2].decode("utf-16-le")
        elif name == "AXSelectedText":
            node["AXValue"] = str(node.get("AXValue") or "") + str(value)
        else:
            node[name] = value
        return 0

    def app_element(self, pid: int) -> str:
        return f"app{pid}"


class QuietReader:
    def pump(self, seconds: float = 0.05) -> None:
        return None


def test_an_insert_is_verified_in_a_field_that_already_holds_more_than_two_hundred_characters():
    nodes = {"f": {"AXRole": "AXTextField", "AXValue": "a" * 250}}
    ax = HostAX(nodes)
    request = Request(target=LONG_APP, operation=BackgroundOperation.TYPE_TEXT, handle="f", text="mundo")
    ports = Ports(accessibility=ax, reader=QuietReader(), events=None, should_stop=lambda: False)

    outcome = deliver(request, ports)

    assert outcome == Delivery("ax-insert", True, effect=Effect.VERIFIED)
    assert nodes["f"]["AXValue"] == "a" * 250 + "mundo"


def test_a_whole_value_longer_than_the_cut_is_read_whole():
    value = "c" * 250
    ax = HostAX({"f": {"AXValue": value}})

    assert read_text_state(ax, "f").value == value
    assert verify.holds_text(ax, "f")


def test_a_selection_longer_than_the_cut_is_compared_whole():
    value = "d" * 250
    covered = HostAX({"f": {"AXValue": value, "AXSelectedText": value}})
    partial = HostAX({"f": {"AXValue": value + "tail", "AXSelectedText": value}})

    assert verify.selection_covers_whole(covered, "f")
    assert not verify.selection_covers_whole(partial, "f")


def test_the_text_state_looks_past_the_cut_of_the_value_and_of_the_selection():
    value = "e" * 260 + " needle"
    selected = "s" * 260 + " selection"
    ax = HostAX({"f": {"AXValue": value, "AXSelectedText": selected}})

    state = read_text_state(ax, "f")

    assert state.value == value and state.selected == selected


@pytest.fixture
def selectable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("runtime.executor.time.sleep", lambda seconds: None)
    monkeypatch.setattr("runtime.executor.TEXT_ARRIVES_S", 0.0)
    monkeypatch.setattr(Executor, "_secure", staticmethod(lambda: False))
    monkeypatch.setattr(Executor, "_text_range", staticmethod(lambda location, length: (location, length)))


def _text_area(value: str) -> tuple[HostAX, object]:
    ax = HostAX({"ta": {"AXRole": "AXTextArea", "AXValue": value, "AXFocused": True}})
    element = Element(id=1, role="AXTextArea", kind="textarea", label="", frame=[10.0, 10.0, 400.0, 200.0],
                      handle="ta", focused=True)
    snapshot = Snapshot(app={"name": "App", "bundle_id": "com.apple.TextEdit", "pid": 7}, elements=[element])

    return ax, snapshot


def test_words_past_the_cut_are_selected(selectable):
    ax, snapshot = _text_area("z" * 260 + " needle here")
    reader = type("Reader", (), {"ax": ax})()

    result = Executor(reader, AllowAll()).run(parse_line('select_text "needle"'), snapshot, "en")

    assert result.status == DONE
    assert ax.nodes["ta"]["AXSelectedText"] == "needle"


def test_words_that_are_not_there_are_still_not_found(selectable):
    ax, snapshot = _text_area("z" * 260)
    reader = type("Reader", (), {"ax": ax})()

    result = Executor(reader, AllowAll()).run(parse_line('select_text "needle"'), snapshot, "en")

    assert result.status != DONE
    assert "AXSelectedTextRange" not in [name for _, name, _ in ax.sets]


class HostURL:
    """A page address as a host hands it over raw: an NSURL, not a string."""

    def __init__(self, text: str) -> None:
        self._text = text

    def absoluteString(self) -> str:
        return self._text


class UrlScreen:
    """A live browser page whose address is far past the cut the tree read applies."""

    def __init__(self, url: str) -> None:
        self.url = url
        self.window, self.page = "window", "page"

    def app_element(self, pid: int) -> int:
        return pid

    def attr_raw(self, handle: object, name: str) -> object:
        if name == "AXFocusedWindow":
            return self.window
        if name == "AXChildren":
            return [self.page]
        if name == "AXURL":
            return HostURL(self.url)
        return None

    def attr(self, handle: object, name: str) -> object:
        return self.attr_raw(handle, name)


class Blank(UrlScreen):
    """The same page, answering an empty address the way a document that navigated away does."""

    def attr_raw(self, handle: object, name: str) -> object:
        if name == "AXURL":
            return ""
        return super().attr_raw(handle, name)


def _truncated_tree(url: str) -> dict:
    return {"_ax": "window", "children": [{"role": "AXWebArea", "_ax": "page", "url": url[:MAX_TEXT]}]}


def test_a_long_document_address_is_kept_whole_and_matched_whole():
    url = "https://example.org/" + "q" * 260
    screen = UrlScreen(url)

    captured = Binding.capture(_truncated_tree(url), screen)

    assert captured is not None and captured.url == url
    assert captured.matches(screen, 7)
    assert not captured.matches(UrlScreen(url + "elsewhere"), 7)


class CountingUrlScreen(UrlScreen):
    def __init__(self, url: str) -> None:
        super().__init__(url)
        self.reads = 0

    def attr_raw(self, handle: object, name: str) -> object:
        if name == "AXURL":
            self.reads += 1
        return super().attr_raw(handle, name)


def test_the_address_is_reread_only_when_the_tree_read_could_have_cut_it():
    short = CountingUrlScreen("https://example.org/")
    cut = CountingUrlScreen("https://example.org/" + "q" * 260)

    Binding.capture({"_ax": "window", "children": [{"role": "AXWebArea", "_ax": "page", "url": short.url}]}, short)
    Binding.capture(_truncated_tree(cut.url), cut)

    assert short.reads == 0
    assert cut.reads == 1


def test_a_whole_address_still_fails_closed_when_the_live_address_is_blank():
    url = "https://example.org/" + "q" * 260
    captured = Binding.capture(_truncated_tree(url), UrlScreen(url))

    assert captured is not None
    assert not captured.matches(Blank(url), 7)


def test_a_long_valid_address_still_allows_a_picture(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(config(), "look", {"enabled": True, "always": True, "strict": False})
    url = "https://example.org/" + "q" * 260
    snapshot = Snapshot(app={"bundle_id": "com.apple.Safari", "pid": 7}, window="Board",
                        binding=Binding("window", (0,), "page", url),
                        elements=[Element(1, "AXButton", "button", "Draw")])

    assert picturebudget.take_context(snapshot) is not None


class DragScreen:
    """A file list whose selected rows the host hands over as its own array."""

    def __init__(self, selected: list, wrap: bool) -> None:
        self.selected = HostArray(selected) if wrap else list(selected)
        self.hits = {35: "name", 135: "folder"}

    def element_at(self, pid: int, x: float, y: float) -> object:
        return self.hits.get(int(x))

    def attr_raw(self, handle: object, name: str) -> object:
        if name == "AXSelectedRows" and handle == "list":
            return self.selected
        if name == "AXParent":
            return {"name": "row", "row": "list"}.get(handle)
        return None


def _drag_elements() -> tuple[Element, Element]:
    source = Element(1, "AXRow", "row", "file.txt", frame=[10.0, 10.0, 50.0, 30.0], handle="row")
    destination = Element(2, "AXRow", "row", "Documents", frame=[110.0, 10.0, 50.0, 30.0], handle="folder")
    return source, destination


@pytest.mark.parametrize("wrap", [True, False])
def test_a_single_selected_row_is_read_through_the_host_array(wrap: bool) -> None:
    source, destination = _drag_elements()

    assert FileGuard(DragScreen(["row"], wrap), 1).matches(source, destination)


@pytest.mark.parametrize("wrap", [True, False])
def test_more_than_one_selected_row_is_refused_whatever_its_type(wrap: bool) -> None:
    source, destination = _drag_elements()

    assert not FileGuard(DragScreen(["row", "other"], wrap), 1).matches(source, destination)
