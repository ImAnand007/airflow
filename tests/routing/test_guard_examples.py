import unicodedata
from pathlib import Path

import pytest
import yaml

from runtime import hush, negation
from runtime.fast import Router
from runtime.me import mask_secrets
from runtime.risklabels import label_risk
from transcription.langid import detect

EXAMPLES = yaml.safe_load(Path(__file__).with_name("guard_examples.yaml").read_text(encoding="utf-8"))


@pytest.mark.parametrize("code", EXAMPLES)
@pytest.mark.parametrize("form", ["NFC", "NFD"])
def test_hold_negative_instructions_even_before_the_language_is_known(code: str, form: str) -> None:
    text = unicodedata.normalize(form, EXAMPLES[code]["cancel"])
    detected = detect(text, default="en")

    assert negation.should_wait(text, detected)
    assert negation.guard(text, detected).holds


@pytest.mark.parametrize("code", EXAMPLES)
def test_mask_a_possessive_credential_announcement_in_auto_mode(code: str) -> None:
    text = EXAMPLES[code]["secret"]
    masked, secrets = mask_secrets(text, detect(text, default="en"))

    assert "ZX1942" not in masked
    assert secrets and "ZX1942" in secrets[0]


@pytest.mark.parametrize("code", EXAMPLES)
def test_urgent_stop_is_recognized_during_another_language_session(code: str) -> None:
    assert hush.is_stop_phrase(EXAMPLES[code]["stop"])


@pytest.mark.parametrize("code", EXAMPLES)
@pytest.mark.parametrize("word,effect", [("send", "send"), ("delete", "delete"), ("buy", "pay")])
def test_imperative_button_labels_are_protected(code: str, word: str, effect: str) -> None:
    label = EXAMPLES[code][word]
    assert label_risk(label) == effect
    assert label_risk(label + ".") == effect
    assert label_risk(label + "…") == effect


def _router() -> Router:
    return Router(apps_index=lambda: {"aurora": "/Aurora.app"}, apps_resolve=lambda *args, **kwargs: None,
                  is_folder=lambda path: False)


@pytest.mark.parametrize("code", EXAMPLES)
def test_scroll_direction_in_automatic_mode(code: str) -> None:
    phrase = EXAMPLES[code]["scroll"]
    steps = _router().parse(phrase, detect(phrase, default="en"), final=True)

    assert [step.line for step in steps] == ["scroll down"]


@pytest.mark.parametrize("code", EXAMPLES)
@pytest.mark.parametrize("form", ["NFC", "NFD"])
def test_a_search_after_launch_is_not_lost_in_the_app_name(code: str, form: str) -> None:
    phrase = unicodedata.normalize(form, EXAMPLES[code]["task"])
    steps = _router().parse(phrase, detect(phrase, default="en"), final=True)

    assert [step.intent for step in steps] == ["open", "search"]


@pytest.mark.parametrize("command, code", [
    ("Nemoj izbrisati datoteku", "hr"),
    ("Niekada netrink failo", "lt"),
])
def test_automatic_language_preserves_negated_deletion(command: str, code: str) -> None:
    detected = detect(command, default="en")

    assert detected == code
    assert negation.should_wait(command, detected)
    assert negation.guard(command, detected).is_dangerous


@pytest.mark.parametrize(("language", "phrase"), [
    ("mt", "Qatt tibgħat il-messaġġ"),
    ("pt", "Não envia a mensagem"),
    ("nl", "Stuur dat bericht niet"),
    ("sk", "Neodosielaj tú správu"),
])
def test_negated_send_is_held_across_automatic_language_fallbacks(language: str, phrase: str) -> None:
    selected = detect(phrase, default="en")

    assert selected == language
    assert negation.should_wait(phrase, selected)
    assert negation.guard(phrase, selected).is_dangerous


def test_cycling_all_languages_keeps_their_separate_negation_tables() -> None:
    tables = {code: negation._words(code) for code in EXAMPLES}

    assert all(negation._words(code) is words for code, words in tables.items())
    assert negation._words("unknown") is negation._words("unavailable")
