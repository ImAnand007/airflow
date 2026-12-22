import os

import pytest

from runtime.fast import READY, WAIT, Router


def router() -> Router:
    return Router(apps_index=lambda: {"safari": "/Example/Safari.app"},
                  apps_resolve=lambda *args, **options: None, is_folder=lambda path: True)


@pytest.mark.parametrize("text", [
    "andá al inicio de la página", "ir al principio de la página", "volvé al inicio de la página",
    "llevame al inicio de la página, por favor", "subí hasta arriba de todo", "subí hasta el principio",
])
def test_the_start_of_the_page_is_a_scroll_to_the_top(text: str) -> None:
    step, = router().parse(text, "es", final=True)

    assert (step.intent, step.status, step.line) == ("scroll", READY, "scroll top")


@pytest.mark.parametrize("text", [
    "al final de la página", "andá al final de la página", "bajá hasta el final",
    "bajá hasta abajo de todo", "bajá hasta el final de la página", "scrolleá hasta el final",
])
def test_the_end_of_the_page_is_a_scroll_to_the_bottom(text: str) -> None:
    step, = router().parse(text, "es", final=True)

    assert (step.intent, step.status, step.line) == ("scroll", READY, "scroll bottom")


@pytest.mark.parametrize(("text", "line"), [
    ("bajar hasta el final", "scroll bottom"), ("bajar hasta abajo de todo", "scroll bottom"),
    ("subir hasta arriba de todo", "scroll top"),
])
def test_the_infinitive_reaches_the_end_and_alone_scrolls_once_nothing_more_is_said(text: str, line: str) -> None:
    whole, = router().parse(text, "es", final=True)
    heard, = router().parse(text.split()[0], "es")
    plain, = router().parse(text.split()[0], "es", quiet_ms=240)

    assert whole.recipe == (line,)
    assert (heard.intent, heard.status) == ("scroll", WAIT)
    assert (plain.intent, plain.status) == ("scroll", READY)


@pytest.mark.parametrize("text", ["andá al inicio", "bajá hasta el final", "andá al final"])
def test_a_place_that_may_still_be_of_the_page_waits_for_the_rest(text: str) -> None:
    step, = router().parse(text, "es")

    assert (step.status, step.line) == (WAIT, None)


@pytest.mark.parametrize("text", ["andá al inicio", "andá al inicio y abrí Safari", "abrí la carpeta de inicio"])
def test_the_start_with_no_page_is_still_the_home_folder(text: str) -> None:
    first = router().parse(text, "es", final=True)[0]

    assert (first.intent, first.status, first.line) == ("open", READY, f'open_path "{os.path.expanduser("~")}"')


@pytest.mark.parametrize("text", ["bajá hasta el final del video", "bajá hasta los comentarios",
                                  "andá al final de la lista", "bajá hasta el final de la lista"])
def test_the_end_of_something_else_is_not_the_end_of_the_page(text: str) -> None:
    steps = router().parse(text, "es", final=True)

    assert all(step.intent != "scroll" for step in steps)
