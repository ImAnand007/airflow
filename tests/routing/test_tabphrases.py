import pytest

from runtime.fast import READY, Router


def router() -> Router:
    return Router(apps_index=lambda: {}, apps_resolve=lambda *args, **options: None)


@pytest.mark.parametrize(("text", "line"), [
    ("abrime una pestaña nueva", "tab new"), ("abrime una nueva pestaña, por favor", "tab new"),
    ("abrí otra pestaña", "tab new"), ("volvé para atrás", "back"), ("volver para atrás", "back"),
])
def test_a_new_tab_and_going_back_need_no_model(text: str, line: str) -> None:
    step, = router().parse(text, "es", final=True)

    assert (step.status, step.recipe) == (READY, (line,))


@pytest.mark.parametrize("text", ["abrime la pestaña de YouTube", "abrime una pestaña nueva con YouTube",
                                  "volvé para atrás un poco", "volvé para atrás diez segundos"])
def test_a_request_that_asks_for_more_is_not_cut_short(text: str) -> None:
    steps = router().parse(text, "es", final=True)

    assert all(not step.recipe for step in steps)
