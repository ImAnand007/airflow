import pytest

from runtime import capacity, lang
from runtime.fast import Router
from transcription import second

LARGE = capacity.Settings(second_hearing=True, whole_sentence_models=True)
NON_STANDALONE = sorted(set(lang.available()) - set(lang.standalone()))


def _unknown(text: str, code: str) -> bool:
    return False


@pytest.mark.parametrize("language", NON_STANDALONE)
@pytest.mark.parametrize("torch", [True, False])
def test_fixed_language_can_use_a_single_multilingual_replay(language: str, torch: bool) -> None:
    opinion = second.from_config(_unknown, torch, LARGE, {}, language=language)

    assert opinion._order() == [language]
    assert opinion._whole is not None
    assert opinion._last is None


@pytest.mark.parametrize("torch", [True, False])
def test_fixed_language_does_not_override_low_memory_policy(torch: bool) -> None:
    policy = capacity.Settings(second_hearing=True)
    opinion = second.from_config(_unknown, torch, policy, {}, language="fr")

    assert opinion._order() == []
    assert opinion.better([object()], "?", "fr") is None


@pytest.mark.parametrize("language", lang.standalone())
def test_an_explicit_language_never_replays_as_another_language(language: str) -> None:
    opinion = second.from_config(_unknown, True, LARGE, {}, language=language)

    assert opinion._order() == [language]
    assert opinion._whole is None


def test_automatic_mode_keeps_the_existing_specialist_models() -> None:
    opinion = second.from_config(_unknown, True, LARGE, {}, language="auto")

    assert sorted(opinion._order()) == sorted(lang.standalone())


def test_unrecognized_language_cannot_select_a_model() -> None:
    with pytest.raises(ValueError):
        second.from_config(_unknown, True, LARGE, {}, language="../example")


def test_a_negative_replay_is_kept_even_if_the_first_word_is_not_a_command() -> None:
    router = Router(apps_index=lambda: {}, is_folder=lambda path: False)
    opinion = second.SecondOpinion(router.understood, ["fr"], whole=lambda chunks, code: "Ne supprime pas le document")

    assert opinion.better([object()], "?", "fr") == ("Ne supprime pas le document", "fr")
