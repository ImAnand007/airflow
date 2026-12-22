from __future__ import annotations

import pytest

from runtime import backgroundedit
from runtime import target as command_target
from runtime.actions import parse_line
from runtime.axtree import Element, Snapshot
from runtime.controlaction import NOT_A_FIELD, fields_for_text
from runtime.executor import DONE, FAILED, REFUSED
from runtime.result import Result
from runtime.safety import ActionPolicy, AllowAll, DenyAll

from tests.support.keyfakes import clipboard
from tests.support.namefakes import FINDER, MUSIC, FakeAS, FakeAX, FakeReader, Quiet

from .background_fakes import FakeEvents

FIELD = "editor"
DEFAULT_NAME = "sin título"
STEM, EXTENSION = "informe", ".txt"
RENAMED = "revisado"


@pytest.fixture(autouse=True)
def clean_target():
    command_target.clear()
    yield
    command_target.clear()


class HostArray:
    def __init__(self, items: list) -> None:
        self._items = items

    def __iter__(self) -> object:
        return iter(self._items)

    def __len__(self) -> int:
        return len(self._items)


class HostValue:
    pass


class AttributeServices(FakeAS):
    def __init__(self, nodes: dict[object, dict[str, object]]) -> None:
        super().__init__()
        self.nodes = nodes

    def AXUIElementCopyAttributeValue(self, handle: object, name: str, output: None) -> tuple[int, object]:
        """Answer a read of the field's selected text, as a real app does."""
        if name not in self.nodes.get(handle, {}):
            return backgroundedit.ATTRIBUTE_UNSUPPORTED, None

        return 0, self.nodes[handle][name]


def put_text(node: dict, text: str) -> None:
    """Insert text over the field's selection, or at the caret when nothing is selected."""
    before, chosen = str(node.get("AXValue") or ""), str(node.get("AXSelectedText") or "")
    at = before.find(chosen) if chosen else len(before)
    node["AXValue"] = before[:at] + text + before[at + len(chosen):]
    node.pop("AXSelectedText", None)


class HostAX(FakeAX):
    refuses_focus = False
    mangles_value = False

    def attr_raw(self, handle: object, name: str) -> object:
        """A host array for children, an opaque value for a frame, plain values otherwise."""
        value = super().attr_raw(handle, name)
        if name == "AXChildren" and value is not None:
            return HostArray(value)
        if name == "AXFrame" and value is not None:
            return HostValue()

        return value

    def set_attr(self, handle: object, name: str, value: object) -> int:
        """Take a value as the whole text and a selection as the part it replaces, as a field does."""
        self.sets.append((handle, name, value))
        node = self.nodes.setdefault(handle, {})
        if name == "AXFocused" and self.refuses_focus:
            return backgroundedit.ATTRIBUTE_UNSUPPORTED
        if name == "AXSelectedText":
            put_text(node, str(value))
        elif name == "AXValue" and self.mangles_value:
            node[name] = str(value).upper()
        else:
            node[name] = value

        return 0


class Typing(Quiet):
    """Post the keys into the fake field, as the app does: over the selection, else at the caret."""

    def _type_text(self, text: str) -> bool:
        self.reader.sent.append(("type", text))
        put_text(self.reader.ax.nodes[FIELD], text)

        return True


class MovingFocus(Typing):
    """Post the keys and then hand the keyboard to another control, as a slow app can."""

    def _type_text(self, text: str) -> bool:
        super()._type_text(text)
        app = self.reader.ax.app_element(FINDER["pid"])
        self.reader.ax.nodes[app]["AXFocusedUIElement"] = "elsewhere"

        return True


def reader_with_editor(secure: bool = False, value: str = DEFAULT_NAME,
                       selected: str | None = DEFAULT_NAME) -> FakeReader:
    """A reader whose app in front reports a live focused text field absent from any read."""
    reader = FakeReader()
    reader.ax = HostAX()
    reader.ax.front_pid = FINDER["pid"]
    app = reader.ax.app_element(FINDER["pid"])
    reader.ax.nodes[app] = {"AXFocusedUIElement": FIELD}
    node = {"AXRole": "AXTextField", "AXValue": value, "AXParent": app}
    if secure:
        node["AXSubrole"] = "AXSecureTextField"
    if selected is not None:
        node["AXSelectedText"] = selected
    reader.ax.nodes[FIELD] = node
    reader.ax.AS = AttributeServices(reader.ax.nodes)

    return reader


def window() -> Snapshot:
    """A read of the app in front that holds no element at all."""
    return Snapshot(app=dict(FINDER), elements=[])


def type_into(reader: FakeReader, confirmer: ActionPolicy, executor_type: type[Quiet] = Quiet,
              text: str = RENAMED) -> Result:
    """Type one word with a quiet executor, and answer what it did."""
    return executor_type(reader, confirmer).run(parse_line(f'type "{text}"'), window(), "es")


def test_a_bare_type_over_the_whole_selected_value_is_typed_with_keys() -> None:
    reader = reader_with_editor()

    result = type_into(reader, AllowAll(), Typing)

    assert result.status == DONE and result.detail == f'the focused field now holds "{RENAMED}"'
    assert reader.ax.nodes[FIELD]["AXValue"] == RENAMED
    assert reader.sent == [("type", RENAMED)] and reader.ax.sets == []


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

    assert result.status == FAILED and result.detail == NOT_A_FIELD
    assert reader.sent == []


def test_a_pre_selected_stem_and_the_full_name_leave_the_full_name_once() -> None:
    reader = reader_with_editor(value=STEM + EXTENSION, selected=STEM)

    result = type_into(reader, AllowAll(), Typing, text=RENAMED + EXTENSION)

    assert result.status == DONE
    assert result.detail == f'the focused field now holds "{RENAMED}{EXTENSION}"'
    assert reader.ax.nodes[FIELD]["AXValue"] == RENAMED + EXTENSION
    assert reader.sent == []


def test_a_pre_selected_stem_and_a_bare_stem_keep_the_extension() -> None:
    reader = reader_with_editor(value=STEM + EXTENSION, selected=STEM)

    result = type_into(reader, AllowAll(), Typing)

    assert result.status == DONE
    assert reader.ax.nodes[FIELD]["AXValue"] == RENAMED + EXTENSION
    assert reader.sent == [("type", RENAMED)]


def test_a_field_with_nothing_selected_takes_the_keys_at_the_caret() -> None:
    reader = reader_with_editor(value=STEM, selected=None)

    result = type_into(reader, AllowAll(), Typing, text=EXTENSION)

    assert result.status == DONE
    assert reader.ax.nodes[FIELD]["AXValue"] == STEM + EXTENSION
    assert reader.sent == [("type", EXTENSION)]


def test_a_typed_field_is_read_back_and_reported_when_the_keys_were_posted() -> None:
    reader = reader_with_editor(value=STEM, selected=None)

    result = type_into(reader, AllowAll(), Typing, text=EXTENSION)

    assert result.detail == f'the focused field now holds "{STEM}{EXTENSION}"'


def test_a_field_that_already_has_the_keyboard_is_not_refocused() -> None:
    reader = reader_with_editor()
    reader.ax.refuses_focus = True

    result = type_into(reader, AllowAll(), Typing)

    assert result.status == DONE and reader.ax.nodes[FIELD]["AXValue"] == RENAMED
    assert not [change for change in reader.ax.sets if change[1] == "AXFocused"]


def test_a_front_write_that_does_not_read_back_is_not_typed_again() -> None:
    reader = reader_with_editor(value=STEM + EXTENSION, selected=STEM)
    reader.ax.mangles_value = True

    result = type_into(reader, AllowAll(), Typing, text=RENAMED + EXTENSION)

    assert result.status == FAILED and reader.sent == []


def test_a_field_that_lost_the_keyboard_is_not_reported_as_the_typed_field() -> None:
    reader = reader_with_editor(value=STEM, selected=None)

    result = type_into(reader, AllowAll(), MovingFocus, text=EXTENSION)

    assert result.detail == "" and reader.sent == [("type", EXTENSION)]


def test_a_secure_live_field_behind_is_never_written_by_the_pid_bridge() -> None:
    reader = reader_with_editor(secure=True)
    reader.ax.nodes[FIELD]["AXWindow"] = "win"
    reader.ax.nodes[f"app{FINDER['pid']}"].update(AXFocusedWindow="win", AXMainWindow="win")
    reader.ax.nodes["win"] = {"AXRole": "AXWindow", "AXWindowNumber": 7}
    assert command_target.pin_window(reader) is not None
    reader.ax.front_pid = MUSIC["pid"]
    executor = Quiet(reader, AllowAll())
    executor.pid_events = FakeEvents()

    result = executor.run(parse_line(f'type "{RENAMED}"'), window(), "es")

    assert result.status == FAILED and executor.pid_events.typed == []
    assert not [change for change in reader.ax.sets if change[1] in ("AXValue", "AXSelectedText")]


@pytest.mark.parametrize("in_page", [True, False])
def test_the_only_field_around_a_page_does_not_take_a_text_that_names_no_place(in_page: bool) -> None:
    around = Element(1, "AXTextField", "textfield", "Address", handle=FIELD)
    control = Element(2, "AXButton", "button", "Letter A", in_web=in_page, handle="letter")

    assert fields_for_text([around, control]) == ([] if in_page else [around])
