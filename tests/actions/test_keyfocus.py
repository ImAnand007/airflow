"""Where the keyboard is and what the keys reach: the app's own focused element, not the read."""
from __future__ import annotations

import pytest

from runtime import controlaction
from runtime.actions import parse_line
from runtime.executor import DONE, FAILED, REFUSED, STALE
from runtime.safety import AllowAll, DenyAll

from tests.support.keyfakes import Handle, Keyboard, LiveReader, button, clipboard, field, row, snapshot


class MovingFocus(AllowAll):
    """Answers yes, but while the question is up the keyboard moves to another control."""

    def __init__(self, reader: LiveReader) -> None:
        self.reader = reader

    def ask(self, question: str, risk, lang_code: str) -> bool:
        self.reader.ax.focus = "send"
        return True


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


def test_a_bare_type_with_several_fields_and_no_focus_goes_where_the_keyboard_is():
    reader = LiveReader()
    keys = Keyboard(reader)

    result = keys.run(parse_line('type "hola"'), snapshot(field(1, "Uno", "one"), field(2, "Dos", "two")), "es")

    assert result.status == DONE and keys.typed == ["hola"]


def test_a_bare_type_with_several_fields_and_no_focus_names_them_in_strict_mode(monkeypatch):
    monkeypatch.setenv("AIRFLOW_STRICT", "1")
    reader = LiveReader()
    reader.ax.says("one", AXRole="AXTextField", AXTitle="Uno")
    reader.ax.says("two", AXRole="AXTextField", AXTitle="Dos")
    keys = Keyboard(reader)
    window = snapshot(field(1, "Uno", "one"), field(2, "Dos", "two"))

    result = keys.run(parse_line('type "hola"'), window, "es")

    assert result.status == FAILED
    assert "#1 textfield" in result.detail and "#2 textfield" in result.detail
    assert keys.typed == []


def test_a_bare_type_takes_the_only_field_that_accepts_edits():
    reader = LiveReader()
    reader.ax.says("writable", AXRole="AXTextField", AXTitle="Buscar", AXReadOnly=False)
    reader.ax.says("frozen", AXRole="AXTextField", AXTitle="Resultado", AXReadOnly=True)
    keys = Keyboard(reader)
    window = snapshot(field(1, "Buscar", "writable"), field(2, "Resultado", "frozen"))

    result = keys.run(parse_line('type "hola"'), window, "es")

    assert result.status == DONE and keys.typed == ["hola"]
    assert reader.ax.sets == [("writable", "AXFocused", True)]


def test_a_secure_field_is_not_the_windows_only_editable_field():
    reader = LiveReader()
    reader.ax.says("secret", AXRole="AXTextField", AXTitle="Clave")
    keys = Keyboard(reader)

    result = keys.run(parse_line('type "hola"'), snapshot(field(handle="secret", secure=True)), "es")

    assert result.status == DONE and reader.ax.sets == []
    assert keys.typed == ["hola"]


def test_a_bare_type_into_a_credential_field_is_asked_about():
    reader = LiveReader()
    reader.ax.says("field", AXRole="AXTextField", AXTitle="Password")
    keys = Keyboard(reader, DenyAll())

    result = keys.run(parse_line('type "hola"'), snapshot(field(label="Password")), "es")

    assert result.status == REFUSED and result.risk == "credentials"
    assert keys.typed == []


def test_a_bare_type_into_a_field_that_holds_text_inserts_at_the_caret():
    reader = LiveReader()
    reader.ax.focus = "field"
    reader.ax.says("field", AXRole="AXTextField", AXTitle="Buscar")
    keys = Keyboard(reader)
    window = snapshot(field(handle="field", focused=True, value="hola"))

    result = keys.run(parse_line('type "mundo"'), window, "es")

    assert result.status == DONE and keys.typed == ["mundo"]
    assert keys.pressed == []


def test_a_named_type_takes_the_place_of_what_the_field_holds():
    reader = LiveReader()
    reader.ax.says("field", AXRole="AXTextField", AXTitle="Buscar")
    keys = Keyboard(reader)

    result = keys.run(parse_line('type #1 "mundo"'), snapshot(field(handle="field", value="hola")), "es")

    assert result.status == DONE and keys.pressed == ["cmd+a"] and keys.typed == ["mundo"]


def test_a_bare_type_refuses_the_control_the_app_says_has_the_keyboard():
    reader = LiveReader()
    reader.ax.focus = "send"
    reader.ax.says("stale", AXRole="AXTextField", AXTitle="Buscar")
    reader.ax.says("send", AXRole="AXButton", AXTitle="Enviar")
    keys = Keyboard(reader)
    window = snapshot(field(handle="stale", focused=True), button(2, "Enviar", "send"))

    result = keys.run(parse_line('type "hola"'), window, "es")

    assert result.status == FAILED and result.detail == controlaction.NOT_A_FIELD
    assert keys.typed == []


def test_enter_on_a_control_that_took_the_keyboard_after_the_read_is_judged_on_that_control():
    reader = LiveReader()
    reader.ax.focus = "send"
    reader.ax.says("opener", AXRole="AXButton", AXTitle="Actions")
    reader.ax.says("send", AXRole="AXButton", AXTitle="Send")
    keys = Keyboard(reader, DenyAll())
    window = snapshot(button(1, "Actions", "opener", focused=True), button(2, "Send", "send"))

    result = keys.run(parse_line("key enter"), window, "en")

    assert result.status == REFUSED and result.risk == "send"
    assert keys.pressed == []


def test_enter_is_not_pressed_when_the_keyboard_moves_while_the_question_is_asked():
    reader = LiveReader()
    reader.ax.focus = "opener"
    reader.ax.says("opener", AXRole="AXButton", AXTitle="Delete account")
    reader.ax.says("send", AXRole="AXButton", AXTitle="Send")
    keys = Keyboard(reader, MovingFocus(reader))
    window = snapshot(button(1, "Delete account", "opener", focused=True), button(2, "Send", "send"))

    result = keys.run(parse_line("key enter"), window, "en")

    assert result.status == STALE and keys.pressed == []


@pytest.mark.parametrize("combo", ["escape", "tab", "left", "down"])
def test_a_key_that_only_dismisses_or_moves_is_not_refused_for_a_focus_change(combo):
    reader = LiveReader()
    reader.ax.focus = "other"
    reader.ax.says("field", AXRole="AXTextField", AXTitle="Buscar")
    keys = Keyboard(reader)
    window = snapshot(field(handle="field", focused=True))

    result = keys.run(parse_line(f"key {combo}"), window, "es")

    assert result.status == DONE and keys.pressed == [combo]


@pytest.mark.parametrize("combo", ["enter", "space", "cmd+s"])
def test_a_key_that_can_commit_is_still_refused_for_a_focus_change(combo):
    reader = LiveReader()
    reader.ax.focus = "other"
    reader.ax.says("field", AXRole="AXTextField", AXTitle="Buscar")
    keys = Keyboard(reader)
    window = snapshot(field(handle="field", focused=True))

    result = keys.run(parse_line(f"key {combo}"), window, "es")

    assert result.status == STALE and keys.pressed == []


def test_a_dismiss_key_still_fails_when_the_front_app_changed():
    reader = LiveReader()
    reader.ax.focus = "other"
    keys = Keyboard(reader)
    window = snapshot(field(handle="field", focused=True))

    reader.front = lambda: {"name": "Otro", "bundle_id": "com.apple.otro", "pid": 99}
    result = keys.run(parse_line("key escape"), window, "es")

    assert result.status == STALE and keys.pressed == []


def test_a_selection_that_fails_with_no_element_points_at_copy_and_names_no_field_text():
    reader = LiveReader()
    reader.ax.focus = "field"
    reader.ax.says("field", AXRole="AXTextField", AXTitle="Buscar", AXValue="Primera línea. La palabra importante.")
    keys = Keyboard(reader)

    result = keys.run(parse_line('select_text "no está"'), snapshot(field(handle="field", focused=True)), "es")

    assert result.status == FAILED
    assert "not on screen as written" in result.detail and "copy" in result.detail
    assert "Primera" not in result.detail and "importante" not in result.detail


def test_a_key_reaches_the_control_that_holds_the_apps_focused_element() -> None:
    reader = LiveReader()
    reader.ax.focus = "text"
    reader.ax.says("row", AXRole="AXRow", AXTitle="documento.txt", AXParent="window")
    reader.ax.says("text", AXRole="AXStaticText", AXParent="row")
    keys = Keyboard(reader)

    result = keys.run(parse_line("key enter"), snapshot(row()), "en")

    assert result.status == DONE and keys.pressed == ["enter"]


@pytest.mark.parametrize("combo", ["cmd+down", "shift+tab"])
def test_a_shortcut_with_a_modifier_is_never_a_plain_move(combo: str) -> None:
    assert controlaction.key_only_dismisses_or_moves(combo) is False


@pytest.mark.parametrize("combo", ["escape", "tab", "left", "down"])
def test_a_bare_dismiss_or_move_key_is_a_plain_move(combo: str) -> None:
    assert controlaction.key_only_dismisses_or_moves(combo) is True


@pytest.mark.parametrize("combo", ["cmd+down", "shift+tab"])
def test_a_shortcut_that_also_commits_is_refused_for_a_focus_change(combo: str) -> None:
    reader = LiveReader()
    reader.ax.focus = "other"
    reader.ax.says("field", AXRole="AXTextField", AXTitle="Buscar")
    keys = Keyboard(reader)
    window = snapshot(field(handle="field", focused=True))

    result = keys.run(parse_line(f"key {combo}"), window, "es")

    assert result.status == STALE and keys.pressed == []
