import pytest

from runtime.fast import BRAIN, READY, WAIT, Router


def router() -> Router:
    return Router(apps_index=lambda: {"safari": "/Example/Safari.app"},
                  apps_resolve=lambda *args, **options: None, is_folder=lambda path: False)


@pytest.mark.parametrize(("text", "code"), [
    ("abrí Safari gracias", "es"), ("abrí Safari, muchas gracias", "es"), ("abrí Safari ya", "es"),
    ("abrí Safari ya mismo", "es"), ("abrí Safari ahora mismo", "es"), ("abrí Safari ya, por favor", "es"),
    ("open Safari right away", "en"),
])
def test_thanks_and_haste_after_a_name_are_not_part_of_it(text: str, code: str) -> None:
    step, = router().parse(text, code, final=True)

    assert (step.status, step.line) == (READY, 'open_app "Safari"')


@pytest.mark.parametrize("text", ["abrí pedidos ya", "abrí pedidos ya gracias"])
def test_a_site_whose_name_ends_like_haste_keeps_its_name(text: str) -> None:
    step, = router().parse(text, "es", final=True)

    assert step.line == 'open_url "https://www.pedidosya.com.ar"'


def test_a_name_that_ends_like_haste_waits_while_it_is_unknown() -> None:
    step, = router().parse("abrí mercado ya", "es")

    assert (step.status, step.line) == (WAIT, None)


@pytest.mark.parametrize("text", ["abrí el primer video ya", "abrí el primer video gracias",
                                  "abrí el primer video por favor"])
def test_a_result_asked_for_politely_is_not_the_site_that_sounds_like_it(text: str) -> None:
    step, = router().parse(text, "es", final=True)

    assert (step.status, step.line) == (BRAIN, None)
