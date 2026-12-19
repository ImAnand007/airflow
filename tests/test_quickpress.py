from __future__ import annotations

import pytest

from runtime.fast import Router, Step
from runtime.routing import Request, Target


class FakeHost:
    def __init__(self, apps: dict[str, str] | None = None) -> None:
        self.apps = apps or {}

    def index(self) -> dict[str, str]:
        """Return only the fictional apps this host knows."""
        return dict(self.apps)

    def resolve(self, name: str, cutoff: float = 0.72, prefix: bool = True) -> None:
        """Never guess an app name from the real machine."""
        return None

    def browser(self) -> None:
        """Have no default browser, so nothing looks outside the fake host."""
        return None


def _router() -> Router:
    host = FakeHost({"notes": "/Fixtures/Notes.app"})
    rules = Router(apps_index=host.index, apps_resolve=host.resolve)
    rules.browser_path = host.browser

    return rules


def _parse(command: str, language: str) -> list[Step]:
    return _router().parse(command, language, final=True)


@pytest.mark.parametrize("language, command, target", [
    ("en", "Hit the close button", Target.CLOSE),
    ("en", "Hit the play button", Target.PLAY),
    ("en", "Could you hit the close button?", Target.CLOSE),
    ("en", "Would you press the play button, please?", Target.PLAY),
    ("en", "Can you click on the close dialog button?", Target.CLOSE),
    ("en", "Please tap the close button", Target.CLOSE),
    ("es", "Presione el botón Cerrar", Target.CLOSE),
    ("es", "Toque el botón de play", Target.PLAY),
    ("es", "Apriete el botón de reproducir", Target.PLAY),
    ("es", "¿Podés pulsar el botón de reproducir?", Target.PLAY),
    ("es", "¿Podrías presionar Cerrar, por favor?", Target.CLOSE),
    ("es", "Haz clic en reproducir", Target.PLAY),
    ("es", "Haga clic en el botón de play", Target.PLAY),
    ("es", "Dale al botón Cerrar", Target.CLOSE),
    ("es", "Dale al botón de reproducir por favor", Target.PLAY),
    ("es", "Presionar el botón Cerrar", Target.CLOSE),
    ("es", "Presioná Cerrar", Target.CLOSE),
    ("es", "Hacer clic en el botón de play", Target.PLAY),
    ("es", "Tocá reproducir", Target.PLAY),
], ids=[
    "en-hit-close", "en-hit-play", "en-polite-hit-close", "en-polite-press-play",
    "en-polite-click-dialog", "en-filler-tap-close", "es-usted-presione-close", "es-usted-toque-play",
    "es-usted-apriete-play", "es-voseo-polite-pulsar-play", "es-voseo-polite-presionar-close",
    "es-tu-haz-clic-play", "es-usted-haga-clic-play", "es-dale-al-boton-close",
    "es-dale-al-boton-play", "es-infinitive-presionar-close", "es-voseo-presiona-close",
    "es-infinitive-hacer-clic-play", "es-voseo-toca-play",
])
def test_press_rules_reach_their_control_with_original_forms(language: str, command: str, target: Target) -> None:
    step, = _parse(command, language)

    assert step.control is not None
    assert step.control.target is target


def test_an_idiomatic_press_verb_keeps_the_named_button_label() -> None:
    step, = _parse("Hit the Dismiss button", "en")

    assert step.control == Request(Target.NAMED, frozenset({"dismiss"}))


@pytest.mark.parametrize("language, command", [
    ("en", "Close"),
    ("en", "Could you close"),
    ("en", "Hit the road"),
    ("en", "Press"),
    ("en", "Close the tab"),
    ("es", "Cerrar"),
    ("es", "¿Podés cerrar?"),
    ("es", "Presione"),
    ("es", "Botón Cerrar"),
    ("es", "Dale al perro"),
    ("es", "Cerrá esta pestaña"),
], ids=[
    "en-bare-close", "en-polite-bare-close", "en-hit-idiom", "en-bare-press", "en-tab-recipe",
    "es-bare-close", "es-polite-bare-close", "es-bare-press", "es-label-only", "es-dale-idiom",
    "es-tab-recipe",
])
def test_press_rules_do_not_turn_bare_labels_or_idioms_into_controls(language: str, command: str) -> None:
    step, = _parse(command, language)

    assert step.control is None
