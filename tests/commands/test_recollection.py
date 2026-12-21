import pytest

from runtime.lang import document
from runtime.recollection import Command, CommandKind, is_prefix, message, parse, reply

REPLY_NAMES = ("remembered", "updated", "value", "missing", "forgotten", "cleared",
               "invalid", "refused", "unavailable")
KEY = {"en": "project code", "es": "codigo del proyecto"}


@pytest.mark.parametrize("language", ["en", "es"])
def test_each_pack_has_every_recollection_section_and_reply(language: str) -> None:
    block = document(language)["recollection"]

    assert set(block["replies"]) == set(REPLY_NAMES)
    assert all(str(block["replies"][name]).strip() for name in REPLY_NAMES)
    assert block["articles"] and block["negations"] and block["markers"]
    assert block["exclusions"] and block["clause_joiners"]
    assert block["remember"]["openers"] and block["remember"]["joiners"]
    assert block["edit"]["openers"] and block["edit"]["joiners"]
    assert block["ask"]["openers"]
    assert block["forget"]["prefixes"]
    assert block["clear"]["phrases"]


@pytest.mark.parametrize("language", ["en", "es"])
@pytest.mark.parametrize("name", REPLY_NAMES)
def test_every_reply_name_renders_a_sentence(language: str, name: str) -> None:
    sentence = message(language, name, key="project code", value="maple")

    assert sentence.strip()
    if name == "value":
        assert "maple" in sentence
    if name in ("remembered", "updated", "missing", "forgotten"):
        assert "project code" in sentence


def test_a_language_without_recollection_returns_nothing() -> None:
    assert parse("remember that project code is maple", "fr") is None
    assert is_prefix("remember that project code is", "fr") is False
    assert message("fr", "remembered", key="project code", value="maple") == ""


@pytest.mark.parametrize(
    ("language", "text", "key", "value"),
    [
        ("en", "remember that project code is maple", "project code", "maple"),
        ("en", "please remember that the project code is maple.", "project code", "maple"),
        ("en", "remember the fact that project code is maple", "project code", "maple"),
        ("en", "remember the fact project code is maple", "project code", "maple"),
        ("es", "recordá que el código del proyecto es maple", "codigo del proyecto", "maple"),
        ("es", "recordar que el código del proyecto es maple", "codigo del proyecto", "maple"),
        ("es", "acordate que el código del proyecto es maple", "codigo del proyecto", "maple"),
        ("es", "recordá el hecho de que el código del proyecto es maple",
         "codigo del proyecto", "maple"),
    ],
)
def test_remember_parses_a_named_fact(language: str, text: str, key: str, value: str) -> None:
    command = parse(text, language)

    assert command == Command(CommandKind.REMEMBER, key=key, value=value)


@pytest.mark.parametrize(
    ("language", "text", "value"),
    [
        ("en", "update the fact project code to oak", "oak"),
        ("en", "update the fact that the project code to oak", "oak"),
        ("en", "change the fact project code to oak", "oak"),
        ("en", "edit the fact project code as oak", "oak"),
        ("en", "set the fact project code with oak", "oak"),
        ("es", "actualizá el hecho del código del proyecto a roble", "roble"),
        ("es", "actualizar el hecho del código del proyecto a roble", "roble"),
        ("es", "cambiar el hecho del código del proyecto a roble", "roble"),
        ("es", "actualizá el hecho de que el código del proyecto a roble", "roble"),
        ("es", "definí el hecho del código del proyecto como roble", "roble"),
        ("es", "corregí el hecho del código del proyecto a roble", "roble"),
    ],
)
def test_edit_changes_a_fact_by_its_key(language: str, text: str, value: str) -> None:
    command = parse(text, language)

    assert command == Command(CommandKind.EDIT, key=KEY[language], value=value)


@pytest.mark.parametrize(
    ("language", "ask", "forget"),
    [
        ("en", "what do you remember about the project code?", "forget the fact project code"),
        ("en", "what is the value of my project code",
         "forget the fact that project code from memory"),
        ("es", "qué recordás sobre el código del proyecto",
         "olvidá el hecho del código del proyecto"),
        ("es", "qué es el valor del código del proyecto",
         "olvidar el hecho del código del proyecto"),
        ("es", "cuál es el valor de mi código del proyecto",
         "olvidate del hecho del código del proyecto"),
    ],
)
def test_ask_and_forget_use_the_same_key_as_remember(language: str, ask: str, forget: str) -> None:
    key = KEY[language]

    assert parse(ask, language) == Command(CommandKind.ASK, key=key)
    assert parse(forget, language) == Command(CommandKind.FORGET, key=key)


@pytest.mark.parametrize(
    ("language", "text"),
    [
        ("en", "delete the file"), ("en", "remove the file"),
        ("en", "set the project code to oak"), ("en", "change the project code to oak"),
        ("en", "what is the weather"), ("en", "tell me the title"),
        ("en", "forget the project code"), ("es", "borrá el archivo"),
        ("es", "cambiá el volumen a 3"), ("es", "qué es esto"),
        ("es", "cuál es la capital"), ("es", "olvidá el código del proyecto"),
    ],
)
def test_ordinary_commands_are_never_recollection(language: str, text: str) -> None:
    assert parse(text, language) is None
    assert is_prefix(text, language) is False


@pytest.mark.parametrize(
    ("language", "text"),
    [
        ("en", "clear all memory"),
        ("en", "forget everything you remember"),
        ("es", "borrá toda la memoria"),
        ("es", "vaciar toda la memoria"),
        ("es", "olvidate de todo lo que recordás"),
        ("es", "borrá todo lo que sabés"),
    ],
)
def test_clear_all_requires_unambiguous_wording(language: str, text: str) -> None:
    assert parse(text, language) == Command(CommandKind.CLEAR)


@pytest.mark.parametrize(
    ("language", "text"),
    [
        ("en", "clear all"),
        ("en", "clear memory"),
        ("en", "forget everything"),
        ("en", "forget all"),
        ("es", "borrá todo"),
    ],
)
def test_ambiguous_clear_wording_fails_closed(language: str, text: str) -> None:
    assert parse(text, language) is None


@pytest.mark.parametrize(
    ("language", "text"),
    [
        ("en", "remember that project code is"),
        ("en", "remember that is maple"),
        ("en", "remember that project code is oak is wood"),
        ("en", "update the fact project code"),
        ("en", "what is"),
        ("en", "what do you remember about"),
        ("en", "forget the fact"),
        ("es", "recordá que el código del proyecto es"),
        ("es", "recordá que es maple"),
        ("es", "actualizá el hecho del código del proyecto"),
        ("es", "cuál es"),
        ("es", "olvidá el hecho"),
        ("es", "borrá el hecho"),
    ],
)
def test_malformed_writes_fail_closed(language: str, text: str) -> None:
    assert parse(text, language) is None


@pytest.mark.parametrize(
    ("language", "text"),
    [
        ("en", "do not remember that project code is maple"),
        ("en", "do not remember the fact that project code is maple"),
        ("en", "never forget the fact project code"),
        ("en", "remember that project code is not maple"),
        ("es", "no recordá que el código del proyecto es maple"),
        ("es", "recordá que el código del proyecto no es maple"),
        ("es", "nunca olvidá el hecho del código del proyecto"),
    ],
)
def test_negated_writes_fail_closed(language: str, text: str) -> None:
    assert parse(text, language) is None


@pytest.mark.parametrize(
    ("language", "text"),
    [
        ("en", "remember that project code is maple and forget the fact project code"),
        ("en", "remember that project code is maple, forget the fact project code"),
        ("en", "remember that project code is maple. forget the fact project code"),
        ("en", "forget the fact project code then open safari"),
        ("en", "clear all memory and remember that x is y"),
        ("es", "recordá que el código es maple y olvidá el hecho el código"),
        ("es", "recordá que el código es maple, olvidá el hecho el código"),
        ("es", "recordá que el código es maple y abrí Safari"),
    ],
)
def test_multi_command_writes_fail_closed(language: str, text: str) -> None:
    assert parse(text, language) is None





@pytest.mark.parametrize(
    ("language", "text"),
    [
        ("en", '"remember that project code is maple"'),
        ("en", "remember that note is forget project code"),
        ("en", "remember that note is 'forget the fact project code'"),
        ("es", "recordá que la nota es olvidá el hecho el código"),
        ("es", "recordá que la nota es remember that x is y"),
        ("es", "recordá que la nota es borrá el hecho el código"),
    ],
)
def test_commands_hidden_in_content_or_quotes_never_match(language: str, text: str) -> None:
    assert parse(text, language) is None


@pytest.mark.parametrize(
    ("language", "text"),
    [
        ("en", "when I say calendar open Calendar"),
        ("en", "remember that calendar means Google Calendar"),
        ("en", "save this as buy coffee"),
        ("en", "run buy coffee"),
        ("es", "cuando digo calendario abrí Calendar"),
        ("es", "recordá que calendario significa Google Calendar"),
        ("es", "guardá esto como comprar café"),
        ("es", "ejecutá comprar café"),
    ],
)
def test_aliases_and_routines_are_not_recollection(language: str, text: str) -> None:
    assert parse(text, language) is None
    assert is_prefix(text, language) is False


def test_replies_are_localized_per_language() -> None:
    remember = Command(CommandKind.REMEMBER, key="project code", value="maple")
    ask = Command(CommandKind.ASK, key="project code")

    assert reply(remember, "en") == "Okay, I will remember project code."
    assert reply(remember, "es") == "Anotado, voy a recordar project code."
    assert reply(ask, "en", "maple") == "project code is maple."
    assert reply(ask, "es") == "No me acuerdo de project code."
    assert reply(Command(CommandKind.FORGET, key="project code"), "en") == "Okay, I forgot project code."
    assert reply(Command(CommandKind.CLEAR), "es") == "Listo, borré todo lo que recordaba."


def test_writes_never_echo_the_value() -> None:
    commands = [Command(CommandKind.REMEMBER, key="project code", value="maple"),
                Command(CommandKind.EDIT, key="project code", value="maple")]

    for language in ("en", "es"):
        for command in commands:
            assert "maple" not in reply(command, language)


def test_invalid_refused_and_unavailable_replies_are_localized() -> None:
    for name in ("invalid", "refused", "unavailable"):
        english = message("en", name, key="project code")
        spanish = message("es", name, key="project code")
        assert english.strip() and spanish.strip() and english != spanish


@pytest.mark.parametrize(
    ("language", "text"),
    [
        ("en", "remem"), ("en", "remember that proj"),
        ("en", "remember the fact proj"), ("en", "remember that project code is maple"),
        ("en", "do not remember that project code is maple"), ("en", "clear all mem"),
        ("en", "update the fact proj"), ("en", "update the fact project code to"),
        ("en", "what do you remember about proj"), ("en", "forget the fact proj"),
        ("es", "reco"), ("es", "recordá que el có"),
        ("es", "recordá el hecho de que el"), ("es", "no recordá que el código es maple"),
        ("es", "borrá toda la me"), ("es", "actualizá el hecho del"),
        ("es", "olvidá el hecho del"), ("es", "qué recordás sobre el có"),
    ],
)
def test_incomplete_or_negated_speech_is_a_recollection_prefix(language: str, text: str) -> None:
    assert is_prefix(text, language) is True


@pytest.mark.parametrize(
    ("language", "text"),
    [
        ("en", ""), ("en", "please"), ("en", "open safari"),
        ("en", "remember to buy milk"), ("en", "delete the file"),
        ("en", "what is the weather"), ("en", "tell me the title"),
        ("es", "abrí Safari"), ("es", "qué hora es"),
        ("es", "cambiá el volumen a 3"), ("es", "qué es esto"),
    ],
)
def test_unrelated_speech_is_not_a_recollection_prefix(language: str, text: str) -> None:
    assert is_prefix(text, language) is False
