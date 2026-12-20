import pytest

from runtime.fast import BRAIN, READY, WAIT, Router, Step


class FakeHost:
    def __init__(self) -> None:
        self.apps = {"notes": "/fixture/Notes.app"}

    def app_index(self) -> dict[str, str]:
        return dict(self.apps)

    def resolve(self, name: str, cutoff: float = 0.72, prefix: bool = True) -> None:
        return None

    def browser_path(self) -> None:
        return None


def router() -> Router:
    host = FakeHost()
    rules = Router(apps_index=host.app_index, apps_resolve=host.resolve)
    rules.browser_path = host.browser_path
    return rules


def steps(text: str, code: str, **kwargs) -> list[Step]:
    return router().parse(text, code, **kwargs)


@pytest.mark.parametrize(
    "text, code, line",
    [
        ("Baja un poco", "es", "scroll down"),
        ("Por favor, desplazá una posición hacia abajo", "es", "scroll down"),
        ("Desplázate un poco hacia abajo", "es", "scroll down"),
        ("¿Podés desplazarte hacia abajo?", "es", "scroll down"),
        ("Mové la vista un paso hacia abajo", "es", "scroll down"),
        ("Sería tan amable de desplazar la pantalla hacia abajo un tramo", "es", "scroll down"),
        ("Desplazar hacia arriba un paso", "es", "scroll up"),
        ("Scrolleá un paso para arriba", "es", "scroll up"),
        ("¿Podés desplazar hacia arriba un paso, por favor?", "es", "scroll up"),
        ("Dale, subí un paso la pantalla", "es", "scroll up"),
        ("¿Sería tan amable de desplazar la vista un paso hacia arriba?", "es", "scroll up"),
        ("Por favor, desplace el contenido un paso hacia arriba", "es", "scroll up"),
        ("Scroll down", "en", "scroll down"),
        ("Please scroll down one step", "en", "scroll down"),
        ("Scroll down a bit", "en", "scroll down"),
        ("Can you scroll down?", "en", "scroll down"),
        ("Move the view down one step", "en", "scroll down"),
        ("Would you kindly scroll the screen down one increment", "en", "scroll down"),
        ("Scroll up one step", "en", "scroll up"),
        ("Scroll up a step", "en", "scroll up"),
        ("Can you scroll up one step, please?", "en", "scroll up"),
        ("Go ahead, scroll up one step", "en", "scroll up"),
        ("Would you kindly scroll up one step?", "en", "scroll up"),
        ("Please scroll the content up one step", "en", "scroll up"),
        # the window is the view like any other, where the words are not a window move
        ("desplazá la ventana hacia abajo", "es", "scroll down"),
        ("move the window down one step", "en", "scroll down"),
    ],
)
def test_quick_scroll_requests_resolve_to_their_direction(text: str, code: str, line: str) -> None:
    result = steps(text, code, final=True)

    assert [(step.intent, step.status, step.line) for step in result] == [("scroll", READY, line)]


@pytest.mark.parametrize(
    "text, code, line",
    [
        ("¿Podrías desplazarte hacia arriba un paso, por favor?", "es", "scroll up"),
        ("Desplace el contenido un tramo hacia abajo", "es", "scroll down"),
        ("Scrolleá el contenido un paso para arriba", "es", "scroll up"),
        ("Mové la vista un toque hacia abajo", "es", "scroll down"),
        ("Desplazar la pantalla hacia abajo un paso", "es", "scroll down"),
        ("Subí el contenido un tramo", "es", "scroll up"),
        ("Podés subir la vista un paso", "es", "scroll up"),
        ("Would you mind scrolling the view down one notch?", "en", "scroll down"),
        ("Move the content up one increment", "en", "scroll up"),
        ("Can you scroll the page up a few steps?", "en", "scroll up"),
        ("Kindly scroll the screen down one step", "en", "scroll down"),
    ],
)
def test_original_scroll_variants_resolve_without_a_model(text: str, code: str, line: str) -> None:
    result = steps(text, code, final=True)

    assert [(step.intent, step.status, step.line) for step in result] == [("scroll", READY, line)]


@pytest.mark.parametrize(
    "text, code",
    [
        ("bajá el volumen", "es"),
        ("subí el volumen", "es"),
        ("andá abajo de la cama", "es"),
        ("bajá hacia arriba", "es"),
        ("subir hacia abajo un paso", "es"),
        ("scroll down to the store", "en"),
    ],
)
def test_non_scroll_requests_do_not_become_scrolls(text: str, code: str) -> None:
    result = steps(text, code, final=True)

    assert all(step.intent != "scroll" for step in result), result


def test_a_scroll_word_does_not_change_a_volume_recipe() -> None:
    result = steps("bajá el volumen", "es", final=True)

    assert [(step.intent, step.status) for step in result] == [("recipe", READY)]


def test_moving_the_window_still_moves_the_window() -> None:
    result = steps("Mové la ventana a la derecha", "es", final=True)

    assert [(step.intent, step.status, step.line) for step in result] == [
        ("window", READY, "window right")
    ]


def test_an_open_request_with_a_polite_scroll_prefix_stays_open() -> None:
    english = steps("Can you open Notes?", "en", final=True)
    spanish = steps("Podés abrir Notes", "es", final=True)

    assert [(step.intent, step.line) for step in english] == [("open", 'open_app "Notes"')]
    assert [(step.intent, step.line) for step in spanish] == [("open", 'open_app "Notes"')]


def test_an_incomplete_scroll_waits_instead_of_firing_greedily() -> None:
    waiting = steps("scroll down one", "en")
    finished = steps("scroll down one", "en", final=True)

    assert [(step.intent, step.status, step.line) for step in waiting] == [("scroll", WAIT, None)]
    assert [(step.intent, step.status, step.line) for step in finished] == [("scroll", BRAIN, None)]


def test_a_scroll_after_open_stays_a_separate_step() -> None:
    opened = steps("Abrí Notes y desplazá la página hacia abajo un paso", "es", final=True)
    resumed = steps("Open Notes. Would you kindly scroll the view down one step?", "en", final=True)

    assert [(step.intent, step.status, step.line) for step in opened] == [
        ("open", READY, 'open_app "Notes"'),
        ("scroll", READY, "scroll down"),
    ]
    assert [(step.intent, step.status, step.line) for step in resumed] == [
        ("open", READY, 'open_app "Notes"'),
        ("scroll", READY, "scroll down"),
    ]
