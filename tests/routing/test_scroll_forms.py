import pytest

from runtime.fast import READY, WAIT, Router, Step, config


def router() -> Router:
    rules = Router(apps_index=lambda: {}, apps_resolve=lambda *args, **kwargs: None)
    rules.browser_path = lambda: None
    return rules


def steps(text: str, code: str, **kwargs) -> list[Step]:
    return router().parse(text, code, **kwargs)


@pytest.mark.parametrize(
    "code, text, line",
    [
        # Spanish: the scroll verb in the voseo, the tú, the usted and the subjunctive, the
        # spelling with a leading e, the infinitive, the light-verb form and the slide family,
        # with no direction: the default way.
        ("es", "scrolea", "scroll down"),
        ("es", "scroleá la página", "scroll down"),
        ("es", "scrollea la página", "scroll down"),
        ("es", "escrolea", "scroll down"),
        ("es", "scrolee la página", "scroll down"),
        ("es", "scrollees", "scroll down"),
        ("es", "escrolear para abajo", "scroll down"),
        ("es", "scrolea un poco", "scroll down"),
        ("es", "scrolea más", "scroll down"),
        ("es", "podés scrolear", "scroll down"),
        ("es", "ahora scrolea", "scroll down"),
        ("es", "scrolea la ventana", "scroll down"),
        ("es", "hacé scroll", "scroll down"),
        ("es", "hacé un scroll", "scroll down"),
        ("es", "haz scroll", "scroll down"),
        ("es", "hacer scroll hacia abajo", "scroll down"),
        ("es", "hacé scroll hacia arriba", "scroll up"),
        ("es", "deslizá para abajo", "scroll down"),
        ("es", "deslizá hacia arriba", "scroll up"),
        ("es", "deslizá la página hacia abajo", "scroll down"),
        # Spanish: a "keep/continue" verb plus a gerund of a scroll verb, whose direction it takes.
        ("es", "seguí bajando", "scroll down"),
        ("es", "continuá bajando", "scroll down"),
        ("es", "seguí subiendo", "scroll up"),
        ("es", "seguí scrolleando", "scroll down"),
        # English: the bare verb, the view object, the light-verb form, the swipe and slide family
        # and the continuation with a gerund.
        ("en", "scroll", "scroll down"),
        ("en", "scroll the page", "scroll down"),
        ("en", "scroll more", "scroll down"),
        ("en", "scroll a bit", "scroll down"),
        ("en", "scroll the window down", "scroll down"),
        ("en", "do a scroll", "scroll down"),
        ("en", "do a swipe", "scroll down"),
        ("en", "keep scrolling", "scroll down"),
        ("en", "continue scrolling", "scroll down"),
        ("en", "swipe down", "scroll down"),
        ("en", "swipe up", "scroll up"),
        ("en", "slide down", "scroll down"),
    ],
)
def test_a_scroll_request_resolves_without_a_model(code: str, text: str, line: str) -> None:
    result = steps(text, code, final=True)

    assert [(step.intent, step.status, step.line) for step in result] == [("scroll", READY, line)]


@pytest.mark.parametrize(
    "code, text",
    [
        ("es", "bajá el volumen"),
        ("es", "subí el volumen"),
        ("es", "subí el archivo"),
        ("es", "deslizá el archivo"),
        ("es", "scroleá el archivo"),
        ("es", "hacé clic en la página"),
        ("es", "mové la ventana"),
        ("es", "bajá hacia arriba"),
        ("es", "andá abajo de la cama"),
        ("en", "scroll the volume"),
        ("en", "scroll the field down"),
        ("en", "scroll down to the store"),
        ("en", "move the window"),
        ("en", "open the file"),
    ],
)
def test_a_request_about_something_other_than_the_view_does_not_scroll(code: str, text: str) -> None:
    result = steps(text, code, final=True)

    assert all(step.intent != "scroll" for step in result), result


@pytest.mark.parametrize(
    "code, text", [("es", "scrolea"), ("es", "hacé scroll"), ("en", "scroll"), ("en", "keep scrolling")]
)
def test_a_scroll_that_names_no_direction_waits_while_the_clause_is_open(code: str, text: str) -> None:
    waiting = steps(text, code)
    closed = steps(text, code, final=True)

    assert [(step.intent, step.status, step.line) for step in waiting] == [("scroll", WAIT, None)]
    assert [step.line for step in closed] == ["scroll down"]


def test_the_direction_of_a_scroll_that_names_none_comes_from_data() -> None:
    default = config()["scroll"]["default_direction"]
    result = steps("scrolea", "es", final=True)

    assert [step.line for step in result] == [f"scroll {default}"]
