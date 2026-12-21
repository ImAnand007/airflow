"""Where the keyboard is: the app's own focused element, not the first row that reports focus."""
from __future__ import annotations

from runtime import selection
from runtime.actions import parse_line
from runtime.executor import DONE, FAILED, STALE, Executor
from runtime.safety import AllowAll

from tests.actions.test_tools import board, element, fake_keys, quiet, reader_for, snap


class Handle:
    """An accessibility handle as the host hands it over: two of them for the same element are
    equal without being the same object."""

    def __init__(self, name: str) -> None:
        self.name = name

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Handle) and other.name == self.name

    def __hash__(self) -> int:
        return hash(self.name)


def focus_app(reader, handle: object) -> None:
    reader.ax.live["app1"] = {"AXFocusedUIElement": handle}


def row(identifier: int = 1, handle: str = "row"):
    return element(identifier, "documento.txt", role="AXRow", kind="row", handle=handle, focused=True)


def field(identifier: int = 2, handle: object = "field", **fields):
    return element(identifier, "Buscar", handle=handle, **fields)


def test_a_bare_type_lands_in_the_apps_focused_field_not_a_focused_row(fake_keys):
    flagged = row()
    reader = reader_for(flagged, field())
    focus_app(reader, "field")

    result = Executor(reader, AllowAll()).run(parse_line('type "hola"'), snap(flagged, field()), "es")

    assert result.status == DONE and fake_keys.typed == ["hola"]


def test_a_bare_paste_lands_in_the_apps_focused_field_not_a_focused_row(fake_keys, board):
    board.text = "hola"
    flagged = row()
    reader = reader_for(flagged, field())
    focus_app(reader, "field")

    result = Executor(reader, AllowAll()).run(parse_line("paste"), snap(flagged, field()), "es")

    assert result.status == DONE and fake_keys.combos == ["cmd+v"]


def test_the_apps_focused_handle_is_matched_by_value_not_by_identity(fake_keys):
    target = field(handle=Handle("field"))
    reader = reader_for(target)
    focus_app(reader, Handle("field"))

    result = Executor(reader, AllowAll()).run(parse_line('type "hola"'), snap(target), "es")

    assert result.status == DONE and fake_keys.typed == ["hola"]


def test_a_named_field_the_app_reports_as_focused_is_not_called_lost(fake_keys):
    target = field(handle="field")
    reader = reader_for(target)
    focus_app(reader, "field")
    reader.ax.live["field"] = {"AXRole": "AXTextField", "AXTitle": "Buscar", "AXFocused": False}

    result = Executor(reader, AllowAll()).run(parse_line('type #2 "hola"'), snap(target), "es")

    assert result.status == DONE and fake_keys.typed == ["hola"]


def test_a_named_field_is_lost_when_the_apps_focus_is_elsewhere(fake_keys):
    target = field(handle="field", focused=True)
    reader = reader_for(target)
    focus_app(reader, "other")
    reader.ax.live["field"] = {"AXRole": "AXTextField", "AXTitle": "Buscar", "AXFocused": True}

    result = Executor(reader, AllowAll()).run(parse_line('type #2 "hola"'), snap(target), "es")

    assert result.status == STALE and result.detail == "the target lost keyboard focus"
    assert fake_keys.typed == []


def test_a_bare_type_focuses_the_windows_only_editable_field(fake_keys):
    target = field()
    reader = reader_for(target)

    result = Executor(reader, AllowAll()).run(parse_line('type "hola"'), snap(target), "es")

    assert result.status == DONE and reader.ax.focused == [("field", "AXFocused", True)]
    assert fake_keys.typed == ["hola"]


def test_a_bare_paste_focuses_the_windows_only_editable_field(fake_keys, board):
    board.text = "hola"
    target = field()
    reader = reader_for(target)

    result = Executor(reader, AllowAll()).run(parse_line("paste"), snap(target), "es")

    assert result.status == DONE and reader.ax.focused == [("field", "AXFocused", True)]
    assert fake_keys.combos == ["cmd+v"]


def test_a_bare_type_with_several_fields_and_no_focus_names_them(fake_keys):
    first, second = field(1, "one"), field(2, "two")
    reader = reader_for(first, second)

    result = Executor(reader, AllowAll()).run(parse_line('type "hola"'), snap(first, second), "es")

    assert result.status == FAILED
    assert "#1 textfield" in result.detail and "#2 textfield" in result.detail
    assert fake_keys.typed == []


def test_a_secure_field_is_not_the_windows_only_editable_field(fake_keys):
    secret = field(1, "secret", secure=True)
    reader = reader_for(secret)

    result = Executor(reader, AllowAll()).run(parse_line('type "hola"'), snap(secret), "es")

    assert result.status == DONE and reader.ax.focused == []
    assert fake_keys.typed == ["hola"]


def test_find_text_ignores_case_accents_and_spacing():
    assert selection.find_text("La canción suena", "cancion") == (3, 7)
    assert selection.find_text("La canción suena", "CANCION") == (3, 7)
    assert selection.find_text("La canción suena", "la   cancion") == (0, 10)


def test_find_text_maps_a_folded_match_back_to_the_original_text():
    assert selection.find_text("El ﬁnal", "final") == (3, 4)
    assert selection.find_text("El ﬁnal", "El ﬁnal") == (0, 7)


def test_absent_detail_names_the_first_words_of_the_field():
    detail = selection.absent_detail("Primera línea. La segunda tiene una palabra importante.")

    assert detail.startswith('that text is not in it; the field begins "Primera línea')
