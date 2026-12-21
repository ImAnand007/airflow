"""A bare type or paste with a dialog in front names it instead of the generic refusal.

Every test reads the real host types through `test_target_real_host.wrapped`: a container walks as
a non-list, a frame comes back opaque, and a failed read leaves its AX error behind.
"""
from __future__ import annotations

import pytest

from runtime import target as command_target
from runtime.actions import parse_line
from runtime.axtree import Element, Snapshot
from runtime.executor import DONE, FAILED

from .test_appkeys import APP, Quiet, button, windowless
from .test_target_real_host import wrapped


def text_field() -> Element:
    return Element(id=1, role="AXTextField", kind="textfield", label="Nombre", handle="f")


@pytest.fixture(autouse=True)
def clean_target():
    command_target.clear()
    yield
    command_target.clear()


def test_a_sheet_with_no_field_is_named_by_its_own_text_not_its_parent_window():
    reader = wrapped(front=APP, running=[APP])
    keys = Quiet(reader)

    result = keys.run(parse_line('type "hola"'),
                      windowless("sheet", "Untitled", texts=["Cerrar la ventana"], elements=[button()]), "en")

    assert result.status == FAILED and keys.typed == []
    assert "sheet" in result.detail and "Cerrar la ventana" in result.detail
    assert "Untitled" not in result.detail and "not an editable text field" not in result.detail


def test_a_bare_paste_with_a_dialog_and_no_field_names_the_dialog():
    reader = wrapped(front=APP, running=[APP])
    keys = Quiet(reader)

    result = keys.run(parse_line("paste"), windowless("dialog", "Abrir", elements=[button()]), "en")

    assert result.status == FAILED and "dialog" in result.detail and "Abrir" in result.detail
    assert "answer or dismiss" in result.detail


def test_a_dialog_without_a_title_is_named_by_its_first_words():
    reader = wrapped(front=APP, running=[APP])
    keys = Quiet(reader)

    result = keys.run(parse_line('type "hola"'), windowless("dialog", "", texts=["Abrir un archivo reciente"]), "en")

    assert result.status == FAILED and "Abrir un archivo reciente" in result.detail


def test_a_dialog_that_holds_no_field_is_named_even_when_its_control_has_the_keyboard():
    reader = wrapped(front=APP, running=[APP])
    keys = Quiet(reader)

    result = keys.run(parse_line('type "hola"'),
                      windowless("dialog", "Guardar cambios", elements=[button(1, "Cancelar", focused=True)]), "en")

    assert result.status == FAILED and "Guardar cambios" in result.detail
    assert "not an editable text field" not in result.detail


def test_a_private_dialog_is_named_without_copying_its_own_text():
    private_app = {"name": "Mail", "bundle_id": "com.apple.Mail", "pid": 99, "path": "/System/Applications/Mail.app"}
    reader = wrapped(front=private_app, running=[private_app])
    keys = Quiet(reader)
    dialog = Snapshot(app=dict(private_app), window="Borrador sin guardar", dialog="dialog",
                      texts=["Asunto del mensaje"], elements=[button()])

    result = keys.run(parse_line('type "hola"'), dialog, "en")

    assert result.status == FAILED and "dialog" in result.detail
    assert "Borrador sin guardar" not in result.detail and "Asunto del mensaje" not in result.detail


def test_a_dialog_that_holds_an_editable_field_still_takes_the_text():
    nodes = {"app71": {}, "f": {"AXRole": "AXTextField", "AXTitle": "Nombre", "AXEnabled": True}}
    reader = wrapped(nodes, front=APP, running=[APP])
    keys = Quiet(reader)

    result = keys.run(parse_line('type "hola"'), windowless("sheet", "Guardar", elements=[text_field()]), "en")

    assert result.status == DONE and keys.typed == ["hola"]


def test_a_bare_type_with_no_dialog_keeps_the_generic_sentence():
    nodes = {"app71": {}, "b": {"AXRole": "AXButton", "AXTitle": "Enviar", "AXEnabled": True}}
    reader = wrapped(nodes, front=APP, running=[APP])
    keys = Quiet(reader)
    window = Snapshot(app=dict(APP), elements=[button(1, "Enviar", focused=True)])

    result = keys.run(parse_line('type "hola"'), window, "en")

    assert result.status == FAILED and result.detail == "the focused element is not an editable text field"
