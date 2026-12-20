import pytest

from runtime.fast import Router


def _router() -> Router:
    return Router(apps_index=lambda: {}, apps_resolve=lambda *args, **kwargs: None,
                  is_folder=lambda path: False)


@pytest.mark.parametrize("command", ["Compare two tracks", "Please compare the layers", "Compare both branches"])
def test_an_explicit_task_marker_outranks_a_near_verb_in_another_language(command: str) -> None:
    router = _router()

    assert router.language(command, "en") == "en"
    assert router.task_like(command, "en")
    assert router.is_task(router.parse(command, "en", final=True), command, "en")


@pytest.mark.parametrize(("language", "text", "expected"), [
    ("en", "Abrí el navegador", "es"),
    ("es", "Open the browser", "en"),
])
def test_a_missing_task_marker_still_allows_normal_fallback(language: str, text: str, expected: str) -> None:
    assert _router().language(text, language) == expected
