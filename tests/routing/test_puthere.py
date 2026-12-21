"""A request to write, paste or put something in a place is a bounded put, never a plain answer."""
from __future__ import annotations

import pytest

from runtime.routing import writes_in_a_place

PUTS = [
    ("es", "buscá en qué año nació Ada Lovelace y escribilo acá"),
    ("es", "buscá una receta de pizza y pegala en una nota"),
    ("es", "andá a Wikipedia, averiguá en qué año nació Ada Lovelace y escribí el año acá"),
    ("en", "find out what year Ada Lovelace was born and write it here"),
    ("en", "search for a pizza recipe and paste it into a note"),
    ("en", "look up the capital of France and put it in a note"),
    ("en", "write it here"),
]

NOT_PUTS = [
    ("es", "buscá un poema de Borges"),
    ("es", "escribí un ensayo"),
    ("es", "en qué año nació Ada Lovelace"),
    ("en", "find the poem and copy it"),
    ("en", "write an essay"),
    ("en", "what year was Ada Lovelace born"),
    ("en", "read the article and tell me"),
    ("en", "find out whether this article was written by X"),
    ("en", "find this type of article"),
    ("en", "find the note about this article"),
    ("en", "find out who was writing this article"),
    ("es", "averiguá si este artículo fue escrito por X"),
]


@pytest.mark.parametrize(("code", "text"), PUTS)
def test_a_request_to_put_something_in_a_place_is_recognized(code: str, text: str) -> None:
    assert writes_in_a_place(text, code)


@pytest.mark.parametrize(("code", "text"), NOT_PUTS)
def test_a_request_that_only_looks_something_up_is_not_a_put(code: str, text: str) -> None:
    assert not writes_in_a_place(text, code)
