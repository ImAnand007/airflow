from __future__ import annotations

import pytest

from runtime.appnotes import spoken


@pytest.mark.parametrize(("lang", "text", "kept"), [
    ("es", "No, siempre guardalo en Descargas.", "siempre guardalo en Descargas"),
    ("es", "no siempre guardarlo en Descargas", "siempre guardarlo en Descargas"),
    ("es", "acá usá siempre la pestaña Compacto", "acá usá siempre la pestaña Compacto"),
    ("es", "en esta app siempre usar la vista de lista", "en esta app siempre usar la vista de lista"),
    ("es", "nunca me la abras en otra ventana", "nunca me la abras en otra ventana"),
    ("es", "no uses nunca el modo oscuro", "no uses nunca el modo oscuro"),
    ("es", "no, ponelo siempre en negrita", "ponelo siempre en negrita"),
    ("es", "nunca se lo mandes a Juan", "nunca se lo mandes a Juan"),
    ("en", "from now on you should use the list view", "from now on you should use the list view"),
    ("es", "No. Ahora siempre usá la vista de lista.", "siempre usá la vista de lista"),
    ("es", "siempre guardalo en Descargas de ahora en más", "siempre guardalo en Descargas de ahora en más"),
    ("es", "de ahora en adelante no uses el modo oscuro", "de ahora en adelante no uses el modo oscuro"),
    ("es", "dale, a partir de ahora abrí los links en una pestaña nueva",
     "a partir de ahora abrí los links en una pestaña nueva"),
    ("en", "no, always save it in Downloads", "always save it in Downloads"),
    ("en", "never use dark mode here", "never use dark mode here"),
    ("en", "always respond in English", "always respond in English"),
    ("en", "make sure to always use the list view", "always use the list view"),
    ("es", "siempre tenés que usar la vista de lista", "siempre tenés que usar la vista de lista"),
    ("es", "desde ahora en adelante usá la vista de lista", "desde ahora en adelante usá la vista de lista"),
    ("es", "de acá en más, no uses el modo oscuro", "de acá en más, no uses el modo oscuro"),
    ("es", "no uses el modo oscuro nunca más", "no uses el modo oscuro nunca más"),
    ("en", "don't use dark mode from now on", "don't use dark mode from now on"),
    ("en", "I want you to always use the list view", "always use the list view"),
    ("en", "from now on don’t use dark mode", "from now on don’t use dark mode"),
    ("en", "don't ever use dark mode", "don't ever use dark mode"),
])
def test_a_general_preference_is_kept_in_the_words_of_the_user(lang: str, text: str, kept: str) -> None:
    assert spoken.rule(text, lang) == spoken.Rule(kept, is_risky=False)


@pytest.mark.parametrize(("lang", "text"), [
    ("es", "guardalo en Descargas"),
    ("es", "mostrame los eventos a partir de ahora"),
    ("es", "no, guardalo en Descargas"),
    ("es", "siempre hace lo mismo"),
    ("es", "siempre anda lento"),
    ("es", "nunca funciona esto"),
    ("es", "poné siempre me quedarás"),
    ("es", "escribí siempre te espero acá"),
    ("es", "¿siempre guardar esto acá?"),
    ("es", "siempre guardalo"),
    ("en", "never mind that"),
    ("en", "it never works"),
    ("en", "play always on my mind"),
    ("es", "no, poné siempre me quedará"),
    ("es", "no, buscar siempre juntos en el sitio"),
    ("es", "acá elegí siempre permitir"),
    ("en", "no, play Always on My Mind"),
    ("en", "I want you to search always sunny"),
    ("en", "no, select always allow"),
    ("en", "don't play never gonna give you up"),
    ("en", "always"),
    ("en", ""),
    ("fr", "toujours enregistrer ici"),
])
def test_a_command_a_remark_or_a_title_is_not_a_rule(lang: str, text: str) -> None:
    assert spoken.rule(text, lang) is None


@pytest.mark.parametrize(("lang", "text"), [
    ("es", "siempre guardalo en Descargas y ahora abrí Notas"),
    ("es", "siempre guardalo en Descargas, pero esta vez en Documentos"),
    ("es", "No, siempre guardalo en Descargas. Abrí Notas."),
    ("en", "always save it in Downloads and now open Notes"),
    ("en", "always save it in Downloads but this time in Documents"),
    ("en", "Never use dark mode. Open Notes."),
])
def test_a_preference_with_something_to_do_now_is_a_command(lang: str, text: str) -> None:
    assert spoken.rule(text, lang) is None


@pytest.mark.parametrize(("lang", "text"), [
    ("es", "no siempre uses la barra lateral"),
    ("es", "no uses siempre la barra lateral"),
    ("en", "don't always use the sidebar"),
])
def test_not_always_is_never_kept_as_always(lang: str, text: str) -> None:
    assert spoken.rule(text, lang) is None


@pytest.mark.parametrize(("lang", "text"), [
    ("es", "nunca preguntes antes de borrar"),
    ("en", "never ask before deleting"),
])
def test_a_preference_about_being_asked_is_not_a_rule(lang: str, text: str) -> None:
    assert spoken.rule(text, lang) is None


@pytest.mark.parametrize(("lang", "text", "is_risky"), [
    ("es", "siempre guardalo y mandalo a Juan", True),
    ("en", "always save it and send it", True),
    ("es", "siempre guardalo y mandáselo a Juan", True),
    ("es", "siempre guardalo y después borralos", True),
    ("es", "nunca borres mis notas", False),
    ("en", "never delete my notes", False),
])
def test_a_risky_step_may_be_forbidden_and_not_ordered(lang: str, text: str, is_risky: bool) -> None:
    rule = spoken.rule(text, lang)

    assert rule is not None and rule.is_risky is is_risky


@pytest.mark.parametrize("text", [
    "from now on you should delete the read emails",
    "from now on I want you to send it to John",
])
def test_an_order_to_do_something_risky_is_never_read_as_forbidding_it(text: str) -> None:
    assert spoken.rule(text, "en") is None


@pytest.mark.parametrize(("lang", "text", "expected"), [
    ("es", "dale, olvidá esa regla", True),
    ("es", "olvidar la última regla", True),
    ("en", "Forget that rule.", True),
    ("en", "forget that rule, please", True),
    ("es", "olvidá esa regla por favor", True),
    ("en", "forget that", False),
    ("en", "forget that rule and open notes", False),
    ("en", "please", False),
    ("fr", "oublie", False),
])
def test_only_a_whole_sentence_forgets_the_last_rule(lang: str, text: str, expected: bool) -> None:
    assert spoken.forgets(text, lang) is expected
