from __future__ import annotations

import pytest

from runtime.fast import BRAIN, READY, Router, Step

INSTALLED = {"notas": "/Fixture/Notas.app", "notes": "/Fixture/Notes.app"}


def _parse(command: str, language: str) -> list[Step]:
    router = Router(apps_index=lambda: INSTALLED, apps_resolve=lambda *_, **__: None, is_folder=lambda _: False)
    router.browser_path = lambda: None

    return router.parse(command, language, final=True)


@pytest.mark.parametrize(("command", "language"), [
    ("anotá esto", "es"),
    ("anotame esto en notas", "es"),
    ("escribí una nota sobre la reunión de ayer", "es"),
    ("creá una nota que se llame lista del súper", "es"),
    ("creá una nota y mandásela a Ana", "es"),
    ("creá una nota con la lista del súper", "es"),
    ("anotá en el calendario la reunión con Ana", "es"),
    ("write a note about the meeting", "en"),
    ("new note called groceries", "en"),
])
def test_words_that_are_not_the_text_of_a_note_are_never_typed_into_it(command: str, language: str) -> None:
    steps = _parse(command, language)

    assert steps
    assert all(step.status == BRAIN and not step.recipe for step in steps)


@pytest.mark.parametrize(("command", "text"), [
    ("anotá que mañana tengo dentista", "mañana tengo dentista"),
    ("creá una nota y escribí comprar pan", "comprar pan"),
    ("anotá comprar pan y leche", "comprar pan y leche"),
    ("escribí una nota que diga esto es una prueba", "esto es una prueba"),
    ("anotá esto es una prueba", "esto es una prueba"),
])
def test_the_dictated_text_of_a_note_is_typed_alone(command: str, text: str) -> None:
    step, = _parse(command, "es")

    assert step.status == READY
    assert step.recipe == ('open_app "Notas"', "key cmd+n", f'type "{text}"')
