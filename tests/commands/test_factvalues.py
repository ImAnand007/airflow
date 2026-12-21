import pytest

from runtime.recollection import Command, CommandKind, parse


@pytest.mark.parametrize(
    ("language", "text", "key", "value"),
    [
        ("en", "remember that project code is Maple-42", "project code", "Maple-42"),
        ("es", "recordá que el nombre es María José", "nombre", "María José"),
        ("es", "recordá que el código del proyecto es Maple-42", "codigo del proyecto", "Maple-42"),
        ("en", "remember that project code is María José", "project code", "María José"),
    ],
)
def test_remember_keeps_the_value_while_normalizing_the_key(
    language: str, text: str, key: str, value: str,
) -> None:
    assert parse(text, language) == Command(CommandKind.REMEMBER, key=key, value=value)


@pytest.mark.parametrize(
    ("language", "text", "value"),
    [
        ("en", "remember that token is sk-live_Abc.123@prod!", "sk-live_Abc.123@prod!"),
        ("en", "remember that endpoint is https://api.example.com/v1?q=1",
         "https://api.example.com/v1?q=1"),
        ("en", "remember that expression is (a+b)", "(a+b)"),
        ("en", "remember that message is wait...", "wait..."),
        ("en", "remember that project code is Maple-42.", "Maple-42"),
        ("es", "cambiá el hecho del código del proyecto a María-José", "María-José"),
    ],
)
def test_values_keep_their_punctuation_and_digits(
    language: str, text: str, value: str,
) -> None:
    command = parse(text, language)

    assert command is not None
    assert command.value == value


@pytest.mark.parametrize(
    ("language", "text"),
    [
        ("en", "remember that x is y. open safari"),
        ("en", "remember that x is y! forget x"),
        ("en", "remember that x is y? do not forget x"),
        ("es", "recordá que x es y. abrí Safari"),
        ("es", "recordá que x es y. no olvidá x"),
        ("en", "remember that x is y.open Safari"),
        ("en", "remember that x is y!forget x"),
        ("en", "remember that x is y?do not forget x"),
        ("es", "recordá que x es y.abrir Safari"),
        ("es", "recordá que x es y!olvidá x"),
    ],
)
def test_multi_sentence_commands_and_negations_fail_closed(language: str, text: str) -> None:
    assert parse(text, language) is None


@pytest.mark.parametrize(
    ("language", "text"),
    [
        ("en", "remember that when I say calendar means Google Calendar"),
        ("en", "remember that calendar means Maple-42"),
        ("es", "recordá que calendario significa Google Calendar"),
        ("es", "RECORDÁ que CALENDARIO SIGNIFICA Google Calendar"),
        ("es", "recordá que el nombre es María José significa algo"),
        ("en", "remember that project code is not Maple-42"),
        ("es", "recordá que el nombre no es María José"),
    ],
)
def test_alias_collisions_and_negated_values_fail_closed(language: str, text: str) -> None:
    assert parse(text, language) is None
