from __future__ import annotations

from runtime import backgroundedit, context, pagetext
from runtime.background import verify

MAX_TEXT = 200


class HostAS:
    def __init__(self, nodes: dict) -> None:
        self.nodes = nodes
        self.actions: dict[object, list[str]] = {}
        self.performed: list[tuple] = []

    def AXUIElementCopyActionNames(self, handle: object, output: object) -> tuple[int, list[str]]:
        return 0, list(self.actions.get(handle, []))

    def AXUIElementCopyAttributeValue(self, handle: object, name: str, output: object) -> tuple[int, object]:
        node = self.nodes.get(handle, {})
        if name not in node:
            return -25205, None
        return 0, node[name]

    def AXUIElementPerformAction(self, handle: object, action: str) -> int:
        self.performed.append((handle, action))
        return 0


class HostAX:
    def __init__(self, nodes: dict) -> None:
        self.nodes = nodes
        self.sets: list[tuple] = []
        self.AS = HostAS(nodes)

    def attr_raw(self, handle: object, name: str) -> object:
        return self.nodes.get(handle, {}).get(name)

    def attr(self, handle: object, name: str) -> object:
        value = self.attr_raw(handle, name)
        return value[:MAX_TEXT] if isinstance(value, str) else value

    def attrs(self, handle: object, names: tuple[str, ...]) -> dict:
        node = self.nodes.get(handle, {})
        return {name: self.attr(handle, name) for name in names if name in node}

    def set_attr(self, handle: object, name: str, value: object) -> int:
        self.sets.append((handle, name, value))
        node = self.nodes.setdefault(handle, {})
        if name != "AXSelectedText":
            node[name] = value
            return 0

        before = str(node.get("AXValue") or "")
        chosen = str(node.get("AXSelectedText") or "")
        at = before.find(chosen) if chosen else -1
        node["AXSelectedText"] = value
        node["AXValue"] = before[:at] + str(value) + before[at + len(chosen):] if at >= 0 else before + str(value)
        return 0


class FrontReader:
    def __init__(self, ax: object, bundle_id: str = "com.example.app") -> None:
        self.ax = ax
        self.bundle_id = bundle_id

    def front(self) -> dict:
        return {"pid": 7, "bundle_id": self.bundle_id}


class SelectionAX(HostAX):
    def app_element(self, pid: int) -> str:
        return "app"

    def attr_raw(self, handle: object, name: str) -> object:
        if handle == "app" and name == "AXFocusedUIElement":
            return "focus"
        return super().attr_raw(handle, name)


class DocumentAX(HostAX):
    def app_element(self, pid: int) -> str:
        return "app"

    def attr_raw(self, handle: object, name: str) -> object:
        if handle == "app" and name == "AXFocusedWindow":
            return "window"
        return super().attr_raw(handle, name)


def test_an_inline_name_past_the_cut_is_verified_whole() -> None:
    value = "x" * 250 + "report.txt"
    ax = HostAX({"field": {"AXRole": "AXTextField", "AXParent": "cell", "AXValue": value,
                           "AXSelectedText": "report.txt"},
                 "cell": {"AXRole": "AXCell"}})
    ax.AS.actions["field"] = ["AXConfirm", "AXCancel"]
    edit = backgroundedit.NameEdit("field", "final.txt", lambda: False)

    assert backgroundedit.replace_name(ax, edit) is True
    assert ax.nodes["field"]["AXValue"] == "x" * 250 + "final.txt"


def test_a_selection_past_the_cut_is_read_whole() -> None:
    selected = "s" * 260
    ax = SelectionAX({"focus": {"AXSelectedText": selected}})

    assert pagetext.selected(FrontReader(ax)) == selected


def test_a_document_address_past_the_cut_is_read_whole() -> None:
    url = "https://example.org/" + "q" * 260
    ax = DocumentAX({"window": {"AXDocument": url}})

    assert context.front_url(FrontReader(ax, bundle_id="com.google.Chrome")) == url


def test_a_press_that_changes_only_text_past_the_cut_is_seen() -> None:
    before = HostAX({"field": {"AXValue": "x" * 250 + "a", "AXEnabled": True}})
    after = HostAX({"field": {"AXValue": "x" * 250 + "b", "AXEnabled": True}})

    assert verify.signature(before, "field") != verify.signature(after, "field")
    assert ("AXValue", "x" * 250 + "a") in verify.signature(before, "field")
