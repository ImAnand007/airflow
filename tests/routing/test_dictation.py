from __future__ import annotations

import pytest

from runtime.fast import BRAIN, READY, Router, Step
from runtime.snapshot import Element, Snapshot
from runtime.writtenhere import is_missing, leave_open

CHAT_APP = {"bundle_id": "com.apple.MobileSMS", "name": "Messages"}
WRITER_APP = {"bundle_id": "com.apple.TextEdit", "name": "TextEdit"}


def _step(text: str, code: str) -> Step:
    router = Router(apps_index=lambda: {"notes": "/Example/Notes.app"}, apps_resolve=lambda *_, **__: None)

    return router.parse(text, code, final=True)[0]


@pytest.mark.parametrize(("text", "code", "lines"), [
    ("escribí hola, ¿cómo andás?", "es", ('type "hola, ¿cómo andás?"',)),
    ("Che, escribí estoy llegando y mandalo.", "es", ('type "estoy llegando"', "key enter")),
    ("tipeá receta de la abuela", "es", ('type "receta de la abuela"',)),
    ('type "quarter past nine"', "en", ('type "quarter past nine"',)),
    ("can you write I'm running late and send it", "en", ('type "I\'m running late"', "key enter")),
    ("type back\\slash", "en", ('type "back\\\\slash"',)),
])
def test_what_is_dictated_is_written_as_it_was_said(text: str, code: str, lines: tuple[str, ...]) -> None:
    step = _step(text, code)

    assert (step.status, step.recipe) == (READY, lines)
    assert step.needs == ("send" if len(lines) > 1 else "text")


@pytest.mark.parametrize(("text", "code"), [
    ("escribí un mail a Juan", "es"), ("escribí instrucciones para el horno", "es"), ("escribí algo lindo", "es"),
    ("escribí hola en el buscador", "es"), ("tipeá la fecha de hoy", "es"), ("tipeá hola y abrí notes", "es"),
    ("write a poem about the sea", "en"), ("write instructions for the oven", "en"), ("write thank you notes", "en"),
    ("type hello in the search box", "en"), ("type hello and open notes", "en"), ("type the date", "en"),
    ("type", "en"), ("escribí", "es"), ("type of thing I would say", "en"),
])
def test_a_text_to_make_up_or_to_put_somewhere_else_is_left_to_a_model(text: str, code: str) -> None:
    assert not any(line.startswith("type ") for line in _step(text, code).recipe)


class _Command:
    def __init__(self, app: dict[str, str], is_focused: bool) -> None:
        field = Element(1, "AXTextArea", "textarea", "Text", focused=is_focused, handle="field", enabled=True)
        self.pre_snap = Snapshot(app=app, window="A window", elements=[field])

    def _screen(self) -> Snapshot:
        return self.pre_snap


def test_enter_said_after_a_text_needs_no_place_that_sends() -> None:
    step = _step("type kind regards and then press enter", "en")

    assert step.recipe == ('type "kind regards"', "key enter") and step.needs == "text"
    assert _step("type on my way and then send it", "en").needs == "send"


def test_nothing_is_written_where_no_text_has_the_keyboard() -> None:
    steps = [_step("type good morning", "en")]

    assert not is_missing(_Command(WRITER_APP, is_focused=True), steps)
    assert [step.status for step in leave_open(_Command(WRITER_APP, is_focused=False), steps)] == [BRAIN]


def test_enter_is_pressed_only_where_it_sends() -> None:
    steps = [_step("send it", "en")]

    assert steps[0].recipe == ("key enter",)
    assert not is_missing(_Command(CHAT_APP, is_focused=True), steps)
    assert is_missing(_Command(WRITER_APP, is_focused=True), steps)
