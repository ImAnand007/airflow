"""Where the keyboard is and what the keys reach: the app's own focused element, not the read."""
from __future__ import annotations

from runtime.actions import parse_line
from runtime.executor import DONE, FAILED, REFUSED, STALE
from runtime.safety import AllowAll, DenyAll

from tests.support.keyfakes import Handle, Keyboard, LiveReader, button, clipboard, field, row, snapshot


def test_a_bare_type_lands_in_the_apps_focused_field_not_a_focused_row():
    reader = LiveReader()
    reader.ax.focus = Handle("field")
    reader.ax.says(Handle("field"), AXRole="AXTextField", AXTitle="Buscar")
    keys = Keyboard(reader)

    result = keys.run(parse_line('type "hola"'), snapshot(row(), field(handle=Handle("field"))), "es")

    assert result.status == DONE and keys.typed == ["hola"]


def test_a_bare_paste_lands_in_the_apps_focused_field_not_a_focused_row():
    reader = LiveReader()
    reader.ax.focus = Handle("field")
    reader.ax.says(Handle("field"), AXRole="AXTextField", AXTitle="Buscar")
    keys = Keyboard(reader)

    with clipboard("hola"):
        result = keys.run(parse_line("paste"), snapshot(row(), field(handle=Handle("field"))), "es")

    assert result.status == DONE and keys.pressed == ["cmd+v"]


def test_a_named_field_the_app_reports_as_focused_is_not_called_lost():
    reader = LiveReader()
    reader.ax.focus = "field"
    reader.ax.says("field", AXRole="AXTextField", AXTitle="Buscar", AXFocused=False)
    keys = Keyboard(reader)

    result = keys.run(parse_line('type #1 "hola"'), snapshot(field(handle="field")), "es")

    assert result.status == DONE and keys.typed == ["hola"]


def test_a_named_field_is_lost_when_the_apps_focus_is_elsewhere():
    reader = LiveReader()
    reader.ax.focus = "other"
    reader.ax.says("field", AXRole="AXTextField", AXTitle="Buscar", AXFocused=True)
    keys = Keyboard(reader)

    result = keys.run(parse_line('type #1 "hola"'), snapshot(field(handle="field", focused=True)), "es")

    assert result.status == STALE and result.detail == "the target lost keyboard focus"
    assert keys.typed == []


def test_a_bare_type_focuses_the_windows_only_editable_field():
    reader = LiveReader()
    reader.ax.says("field", AXRole="AXTextField", AXTitle="Buscar")
    keys = Keyboard(reader)

    result = keys.run(parse_line('type "hola"'), snapshot(field()), "es")

    assert result.status == DONE and reader.ax.sets == [("field", "AXFocused", True)]
    assert keys.typed == ["hola"]


def test_a_bare_paste_focuses_the_windows_only_editable_field():
    reader = LiveReader()
    reader.ax.says("field", AXRole="AXTextField", AXTitle="Buscar")
    keys = Keyboard(reader)

    with clipboard("hola"):
        result = keys.run(parse_line("paste"), snapshot(field()), "es")

    assert result.status == DONE and reader.ax.sets == [("field", "AXFocused", True)]
    assert keys.pressed == ["cmd+v"]


def test_a_bare_type_with_several_fields_and_no_focus_names_them():
    reader = LiveReader()
    reader.ax.says("one", AXRole="AXTextField", AXTitle="Uno")
    reader.ax.says("two", AXRole="AXTextField", AXTitle="Dos")
    keys = Keyboard(reader)
    window = snapshot(field(1, "Uno", "one"), field(2, "Dos", "two"))

    result = keys.run(parse_line('type "hola"'), window, "es")

    assert result.status == FAILED
    assert "#1 textfield" in result.detail and "#2 textfield" in result.detail
    assert keys.typed == []


def test_a_secure_field_is_not_the_windows_only_editable_field():
    reader = LiveReader()
    reader.ax.says("secret", AXRole="AXTextField", AXTitle="Clave")
    keys = Keyboard(reader)

    result = keys.run(parse_line('type "hola"'), snapshot(field(handle="secret", secure=True)), "es")

    assert result.status == DONE and reader.ax.sets == []
    assert keys.typed == ["hola"]


