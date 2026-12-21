import pytest

from runtime.recollection import is_prefix, parse


@pytest.mark.parametrize(
    ("language", "text"),
    [
        ("en", "remember that project code is maple and forget the fact project code"),
        ("en", "forget the fact project code then open safari"),
        ("en", "clear all memory and remember that x is y"),
        ("es", "recordá que el código es maple y olvidá el hecho el código"),
        ("es", "recordá que el código es maple y abrí Safari"),
    ],
)
def test_compound_memory_requests_stay_recollection_prefixes(language: str, text: str) -> None:
    assert parse(text, language) is None
    assert is_prefix(text, language) is True


@pytest.mark.parametrize(
    ("language", "text"),
    [
        ("en", "open safari and play music"),
        ("en", "remember to buy milk and eggs"),
        ("es", "abrí Safari y reproducí música"),
        ("es", "recordá comprar leche y huevos"),
    ],
)
def test_ordinary_commands_with_joiners_are_not_recollection_prefixes(
    language: str, text: str,
) -> None:
    assert parse(text, language) is None
    assert is_prefix(text, language) is False
