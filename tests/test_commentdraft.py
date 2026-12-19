import pytest

from runtime.actions import Action
from runtime.answerrequest import AnswerRequest
from runtime.axtree import Element, Snapshot


def draft_window(*fields: Element) -> Snapshot:
    return Snapshot(app={"bundle_id": "com.google.Chrome"}, window="YouTube", elements=list(fields))


@pytest.mark.parametrize(("label", "role"), [
    ("Search", "AXTextField"), ("Buscar", "AXTextArea"), ("Email", "AXTextField"),
    ("Search comments", "AXTextField"), ("Buscar comentarios", "AXTextArea"),
    ("Add a comment", "AXSearchField"), ("Contraseña", "AXTextField"),
])
def test_a_comment_cannot_land_in_an_unrelated_field(label: str, role: str) -> None:
    field = Element(1, role, "textfield", label, focused=True, in_web=True)
    request = AnswerRequest("Escribí un comentario", "es")

    assert not request.allows(Action("type", text="hola"), draft_window(field))


@pytest.mark.parametrize("label", ["Añadir un comentario…", "Escribí un comentario", "Add a comment..."])
def test_a_placeholder_reveals_the_editor_but_never_posts(label: str) -> None:
    reveal = Element(1, "AXButton", "button", label, in_web=True)
    submit = Element(2, "AXButton", "button", "Comment", in_web=True)
    request = AnswerRequest("Draft a comment", "en")
    window = draft_window(reveal, submit)

    assert request.allows(Action("press", target=1), window)
    assert not request.allows(Action("press", target=2), window)
    assert not request.allows(Action("key", text="enter"), window)


def test_a_comment_needs_a_single_live_editable_destination() -> None:
    editor = Element(1, "AXTextArea", "textarea", "Comment", focused=True, in_web=True)
    other = Element(2, "AXTextField", "textfield", "Search", focused=True, in_web=True)
    request = AnswerRequest("Draft a comment", "en")
    write = Action("type", text="hello")

    assert request.allows(write, draft_window(editor))
    assert not request.allows(write, draft_window(editor, other))
    editor.enabled = False
    assert not request.allows(write, draft_window(editor))
    editor.enabled = True
    editor.seen = True
    assert not request.allows(write, draft_window(editor))
