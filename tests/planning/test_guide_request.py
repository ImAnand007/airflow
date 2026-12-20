from __future__ import annotations

import pytest

from runtime.guide.request import is_guide_request
from runtime.lang import document

ENGLISH = [
    "how do I change the wallpaper",
    "how do you save a file",
    "how can I open the menu",
    "how should I rename this",
    "how to print a page",
    "where is the settings",
    "where are the downloads",
    "where can I find the trash",
    "where do I change the language",
    "show me how to save",
    "show me where the button is",
    "teach me how to copy",
    "explain how to share",
    "hey, how do I take a screenshot",
    "okay, where is the printer",
    "please show me how to print",
    "go ahead and how do I zoom",
]

SPANISH = [
    "cómo hago para cambiar el fondo",
    "como hago para cambiar el fondo",
    "cómo se hace una carpeta nueva",
    "cómo se usa este botón",
    "cómo puedo cambiar el idioma",
    "qué hago para guardar",
    "dónde está la configuración",
    "dónde están los ajustes",
    "dónde queda el botón",
    "dónde puedo encontrar la papelera",
    "mostrame cómo guardar",
    "mostrar cómo guardar",
    "mostrarme cómo guardar",
    "mostrame dónde está",
    "enseñame cómo copiar",
    "enseñame a usar esto",
    "enseñame esto",
    "enseñar cómo compartir",
    "explicame cómo compartir",
    "explicar cómo compartir",
    "che, mostrame cómo guardar",
    "dale, dónde está la papelera",
    "por favor explicame cómo",
]

ACTING = [
    ("en", "open Safari"),
    ("en", "press Enter"),
    ("en", "scroll down"),
    ("en", "show me the photos"),
    ("en", "send the email"),
    ("en", "what is the price"),
    ("es", "abrí Safari"),
    ("es", "bajá la página"),
    ("es", "mostrame la foto"),
    ("es", "mandá el mensaje"),
    ("es", "poné música"),
]


@pytest.mark.parametrize("text", ENGLISH)
def test_english_questions_open_guide_mode(text: str) -> None:
    assert is_guide_request(text, "en")


@pytest.mark.parametrize("text", SPANISH)
def test_spanish_questions_open_guide_mode(text: str) -> None:
    assert is_guide_request(text, "es")


@pytest.mark.parametrize(("lang", "text"), ACTING)
def test_requests_that_act_do_not_open_guide_mode(lang: str, text: str) -> None:
    assert not is_guide_request(text, lang)


@pytest.mark.parametrize(("lang", "text"), [("en", ""), ("en", "hey"), ("es", "che"), ("es", "   ")])
def test_nothing_or_a_filler_alone_does_not_open_guide_mode(lang: str, text: str) -> None:
    assert not is_guide_request(text, lang)


def test_english_questions_do_not_open_guide_mode_in_spanish() -> None:
    assert not is_guide_request("how do I change the wallpaper", "es")


def test_spanish_questions_do_not_open_guide_mode_in_english() -> None:
    assert not is_guide_request("cómo hago para cambiar el fondo", "en")


@pytest.mark.parametrize("code", ["es", "en"])
def test_the_pack_has_question_openers(code: str) -> None:
    openers = document(code)["guide"]["openers"]

    assert openers
    assert all(isinstance(opener, str) and opener.strip() for opener in openers)


def test_a_language_without_openers_never_opens_guide_mode() -> None:
    assert not is_guide_request("como faco para mudar o fundo", "pt")
    assert not is_guide_request("abrir Safari", "de")
