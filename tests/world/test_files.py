from __future__ import annotations

import pytest

from runtime.world.learn import learn
from runtime.world.match import known
from runtime.world.schema import World

from .episodes import episode, lines, step

EDITOR = ("com.example.editor", "Editor")


def learned(request: str, *acted: str, lang: str = "es") -> World:
    return learn(World(), episode(request, *(step(line, EDITOR) for line in acted), lang=lang))[0]


def ran(world: World, transcript: str, lang: str = "es") -> list[str] | None:
    """The values that a sentence gives to the skill of the only request."""
    found = known(world, transcript, lang, EDITOR[0])

    return list(found[0].arguments) if found else None


@pytest.mark.parametrize(("lang", "request_text", "path", "other", "other_path"), [
    ("es", "abrí el archivo compras de Documentos", "~/Documents/compras.txt",
     "abrí el archivo tareas de Documentos", "~/Documents/tareas.txt"),
    ("en", "open the file groceries in Downloads", "~/Downloads/groceries.pdf",
     "open the file taxes in Downloads", "~/Downloads/taxes.pdf"),
])
def test_a_file_is_known_by_the_name_that_was_said(
        lang: str, request_text: str, path: str, other: str, other_path: str) -> None:
    world = learned(request_text, f'open_path "{path}"', lang=lang)

    assert ran(world, other, lang) == [other_path]


def test_a_dictated_text_is_saved_under_another_name() -> None:
    world = learned("creá un documento que diga comprar pan mañana y guardalo como compras en Documentos",
                    "key cmd+n", 'type "comprar pan mañana"', 'save "~/Documents/compras.txt"')

    said = "creá un documento que diga {} y guardalo como {} en Documentos"
    assert ran(world, said.format("llamar a Ana temprano", "tareas")) == ["llamar a Ana temprano",
                                                                          "~/Documents/tareas.txt"]
    assert ran(world, said.format("llamar a Ana y mandásela", "tareas")) is None
    assert ran(world, said.format("hola", "../tareas")) is None
    assert ran(world, said.format("hola", "tareas").replace("Documentos", "Descargas")) is None
    assert "comprar" not in str(world)


@pytest.mark.parametrize(("request_text", "path"), [
    ("abrí el archivo compras de Descargas", "~/Documents/compras.txt"),
    ("abrí el archivo compras de Documentos", "~/Documents/compras/compras.txt"),
    ("abrí el archivo compras", "~/Documents/Ana/compras.txt"),
    ("abrí la página compras", "https://example.com/compras"),
])
def test_a_file_in_a_folder_that_was_not_said_so_is_not_a_known_request(request_text: str, path: str) -> None:
    assert learned(request_text, f'open_path "{path}"').requests == ()


def test_the_name_with_its_extension_takes_only_another_file() -> None:
    world = learned("abrí el archivo compras.txt de Documentos", 'open_path "~/Documents/compras.txt"')

    assert ran(world, "abrí el archivo tareas.pdf de Documentos") == ["~/Documents/tareas.pdf"]
    assert ran(world, "abrí el archivo tareas de Documentos") is None


def test_the_steps_keep_the_whole_path_as_their_value() -> None:
    (skill,) = learned("abrí el archivo compras de Documentos", 'open_path "~/Documents/compras.txt"').skills.values()

    assert lines(skill.steps) == ['open_path "{path}"']
