import pytest

from transcription import config
from transcription.scripts import voice_profile


@pytest.mark.parametrize("language", ["es", "en", "fr", "de", "pt", "it", "pl"])
def test_fixed_latin_language_masks_foreign_tokens_before_decoding(language: str) -> None:
    profile = voice_profile(config()["multilingual"], language, "ru")
    assert profile.scripts == ("latin",)
    assert profile.prior == ()


def test_automatic_keeps_all_languages_and_gives_system_script_a_soft_prior() -> None:
    profile = voice_profile(config()["multilingual"], "auto", "es")
    assert set(profile.scripts) == {"latin", "greek", "cyrillic"}
    assert profile.prior == ("latin",)
    assert -4 < profile.penalty < 0


@pytest.mark.parametrize(("language", "script"), [("ru", "cyrillic"), ("uk", "cyrillic"), ("el", "greek")])
def test_non_latin_languages_still_accept_product_names(language: str, script: str) -> None:
    profile = voice_profile(config()["multilingual"], language, "es")
    assert set(profile.scripts) == {"latin", script}
    assert voice_profile(config()["multilingual"], "auto", language).prior == profile.scripts
