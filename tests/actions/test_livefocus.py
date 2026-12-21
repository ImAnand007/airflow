from __future__ import annotations

from runtime.actions import parse_line
from runtime.axtree import Snapshot
from runtime.executor import DONE, FAILED, REFUSED
from runtime.result import Result
from runtime.safety import ActionPolicy, AllowAll, DenyAll

from tests.support.keyfakes import clipboard
from tests.support.namefakes import FINDER, FakeAX, FakeReader, Quiet

FIELD = "editor"
DEFAULT_NAME = "sin título"


class HostArray:
    def __init__(self, items: list) -> None:
        self._items = items

    def __iter__(self) -> object:
        return iter(self._items)

    def __len__(self) -> int:
        return len(self._items)


class HostValue:
    pass


class HostAX(FakeAX):
    def attr_raw(self, handle: object, name: str) -> object:
        """A host array for children, an opaque value for a frame, plain values otherwise."""
        value = super().attr_raw(handle, name)
        if name == "AXChildren" and value is not None:
            return HostArray(value)
        if name == "AXFrame" and value is not None:
            return HostValue()

        return value


def reader_with_editor(secure: bool = False, selected: str | None = DEFAULT_NAME) -> FakeReader:
    """A reader whose app in front reports a live focused text field absent from any read."""
    reader = FakeReader()
    reader.ax = HostAX()
    reader.ax.front_pid = FINDER["pid"]
    app = reader.ax.app_element(FINDER["pid"])
    reader.ax.nodes[app] = {"AXFocusedUIElement": FIELD}
    node = {"AXRole": "AXTextField", "AXValue": DEFAULT_NAME, "AXParent": app}
    if secure:
        node["AXSubrole"] = "AXSecureTextField"
    if selected is not None:
        node["AXSelectedText"] = selected
    reader.ax.nodes[FIELD] = node

    return reader


def window() -> Snapshot:
    """A read of the app in front that holds no element at all."""
    return Snapshot(app=dict(FINDER), elements=[])


def type_into(reader: FakeReader, confirmer: ActionPolicy) -> Result:
    """Type one word with a quiet executor, and answer what it did."""
    return Quiet(reader, confirmer).run(parse_line('type "tareas"'), window(), "es")


def test_a_bare_type_lands_in_the_live_focused_field_absent_from_the_read() -> None:
    reader = reader_with_editor()

    result = type_into(reader, AllowAll())

    assert result.status == DONE and result.detail == 'the focused field now holds "tareas"'
    assert reader.ax.nodes[FIELD]["AXValue"] == "tareas"
    assert reader.sent == []


def test_a_bare_paste_lands_in_the_live_focused_field_absent_from_the_read() -> None:
    reader = reader_with_editor()

    with clipboard("hola"):
        result = Quiet(reader, AllowAll()).run(parse_line("paste"), window(), "es")

    assert result.status == DONE and reader.sent == [("press", "cmd+v")]


def test_a_live_secure_field_is_classified_before_anything_is_sent() -> None:
    reader = reader_with_editor(secure=True)

    result = type_into(reader, DenyAll())

    assert (result.status, result.risk) == (REFUSED, "credentials")
    assert reader.sent == []
    assert not [change for change in reader.ax.sets if change[1] in ("AXValue", "AXSelectedText")]


def test_a_non_editable_live_focus_still_refuses_with_the_existing_detail() -> None:
    reader = FakeReader()
    reader.ax = HostAX()
    reader.ax.front_pid = FINDER["pid"]
    app = reader.ax.app_element(FINDER["pid"])
    reader.ax.nodes[app] = {"AXFocusedUIElement": "send"}
    reader.ax.nodes["send"] = {"AXRole": "AXButton", "AXTitle": "Enviar"}

    result = type_into(reader, AllowAll())

    assert result.status == FAILED and result.detail == "the focused element is not an editable text field"
    assert reader.sent == []
