import pytest

from runtime.lang import document
from runtime.recollection import Command, CommandKind, is_prefix, message, parse, reply

REPLY_NAMES = ("remembered", "updated", "value", "missing", "forgotten", "cleared")


@pytest.mark.parametrize("language", ["en", "es"])
def test_each_pack_has_every_recollection_section_and_reply(language: str) -> None:
    block = document(language)["recollection"]

    assert set(block["replies"]) == set(REPLY_NAMES)
    assert all(str(block["replies"][name]).strip() for name in REPLY_NAMES)
    assert block["articles"] and block["negations"] and block["markers"] and block["exclusions"]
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
    if name != "cleared":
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
        ("es", "recordá que el código del proyecto es maple", "codigo del proyecto", "maple"),
        ("es", "recordar que el código del proyecto es maple", "codigo del proyecto", "maple"),
        ("es", "acordate que el código del proyecto es maple", "codigo del proyecto", "maple"),
    ],
)
def test_remember_parses_a_named_fact(language: str, text: str, key: str, value: str) -> None:
    command = parse(text, language)

    assert command == Command(CommandKind.REMEMBER, key=key, value=value)


@pytest.mark.parametrize(
    ("language", "text", "value"),
    [
        ("en", "change project code to oak", "oak"),
        ("en", "update the project code as oak", "oak"),
        ("en", "set project code with oak", "oak"),
        ("es", "cambiá el código del proyecto a roble", "roble"),
        ("es", "cambiar el código del proyecto a roble", "roble"),
        ("es", "actualizá el código del proyecto a roble", "roble"),
        ("es", "definí el código del proyecto como roble", "roble"),
        ("es", "poné el código del proyecto en roble", "roble"),
        ("es", "editá el código del proyecto a roble", "roble"),
    ],
)
def test_edit_changes_a_fact_by_its_key(language: str, text: str, value: str) -> None:
    key = "project code" if language == "en" else "codigo del proyecto"
    command = parse(text, language)

    assert command == Command(CommandKind.EDIT, key=key, value=value)


@pytest.mark.parametrize(
    ("language", "ask", "forget"),
    [
        ("en", "what is the project code?", "forget the project code"),
        ("en", "what's my project code", "remove project code from memory"),
        ("es", "cuál es el código del proyecto", "olvidá el código del proyecto"),
        ("es", "qué vale el código del proyecto", "olvidar el código del proyecto"),
        ("es", "decime qué es el código del proyecto", "olvidate del código del proyecto"),
    ],
)
def test_ask_and_forget_use_the_same_key_as_remember(language: str, ask: str, forget: str) -> None:
    key = "project code" if language == "en" else "codigo del proyecto"

    assert parse(ask, language) == Command(CommandKind.ASK, key=key)
    assert parse(forget, language) == Command(CommandKind.FORGET, key=key)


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
        ("en", "edit project code"),
        ("en", "what is"),
        ("en", "forget"),
        ("es", "recordá que el código del proyecto es"),
        ("es", "recordá que es maple"),
        ("es", "cambiá el código del proyecto"),
        ("es", "cuál es"),
        ("es", "olvidá"),
    ],
)
def test_malformed_writes_fail_closed(language: str, text: str) -> None:
    assert parse(text, language) is None


@pytest.mark.parametrize(
    ("language", "text"),
    [
        ("en", "do not remember that project code is maple"),
        ("en", "never forget project code"),
        ("en", "remember that project code is not maple"),
        ("es", "no recordá que el código del proyecto es maple"),
        ("es", "recordá que el código del proyecto no es maple"),
        ("es", "nunca olvidá el código del proyecto"),
    ],
)
def test_negated_writes_fail_closed(language: str, text: str) -> None:
    assert parse(text, language) is None


@pytest.mark.parametrize(
    ("language", "text"),
    [
        ("en", "remember that project code is maple and forget project code"),
        ("en", "remember that project code is maple, forget project code"),
        ("en", "remember that project code is maple. forget project code"),
        ("es", "recordá que el código es maple y olvidá el código"),
        ("es", "clear all memory and remember that x is y"),
    ],
)
def test_multi_command_writes_fail_closed(language: str, text: str) -> None:
    assert parse(text, language) is None


@pytest.mark.parametrize(
    ("language", "text"),
    [
        ("en", '"remember that project code is maple"'),
        ("en", "remember that note is forget project code"),
        ("en", "remember that note is 'forget project code'"),
        ("es", "recordá que la nota es olvidá el código"),
        ("es", "recordá que la nota es remember that x is y"),
        ("es", "recordá que la nota es borrá el código"),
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

    assert reply(remember, "en") == "Okay, I will remember that project code is maple."
    assert reply(remember, "es") == "Anotado, voy a recordar que project code es maple."
    assert reply(ask, "en", "maple") == "project code is maple."
    assert reply(ask, "es") == "No me acuerdo de project code."
    assert reply(Command(CommandKind.FORGET, key="project code"), "en") == "Okay, I forgot project code."
    assert reply(Command(CommandKind.CLEAR), "es") == "Listo, borré todo lo que recordaba."


@pytest.mark.parametrize(
    ("language", "text"),
    [
        ("en", "remem"),
        ("en", "remember that proj"),
        ("en", "remember that project code is maple"),
        ("en", "do not remember that project code is maple"),
        ("en", "clear all mem"),
        ("en", "change project code to"),
        ("es", "reco"),
        ("es", "recordá que el có"),
        ("es", "no recordá que el código es maple"),
        ("es", "borrá toda la me"),
        ("es", "cambiá el código del proyecto a"),
    ],
)
def test_incomplete_or_negated_speech_is_a_recollection_prefix(language: str, text: str) -> None:
    assert is_prefix(text, language) is True


@pytest.mark.parametrize(
    ("language", "text"),
    [
        ("en", ""),
        ("en", "please"),
        ("en", "open safari"),
        ("en", "remember to buy milk"),
        ("en", "what time is it"),
        ("es", "abrí Safari"),
        ("es", "qué hora es"),
    ],
)
def test_unrelated_speech_is_not_a_recollection_prefix(language: str, text: str) -> None:
    assert is_prefix(text, language) is False
