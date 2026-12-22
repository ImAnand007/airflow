import pytest

from runtime.fast import Router


@pytest.mark.parametrize("code, text", [("en", "open sound cloud"), ("es", "abrí sound cloud")])
def test_spacing_keeps_the_same_installed_destination(code: str, text: str) -> None:
    router = Router(apps_index=lambda: {"soundcloud": "/SoundCloud.app"})

    step, = router.parse(text, code, final=True)

    assert step.line == 'open_app "SoundCloud"'


def test_compact_name_does_not_shadow_an_unrelated_site() -> None:
    router = Router(apps_index=lambda: {"googlemail": "/GoogleMail.app"})

    step, = router.parse("open google mail", "en", final=True)

    assert step.line == 'open_url "https://mail.google.com"'


def test_the_installed_app_is_chosen_while_the_sentence_goes_on() -> None:
    router = Router(apps_index=lambda: {"chatgpt": "/ChatGPT.app"})

    partial, = router.parse("abrí chat gpt", "es")
    final, = router.parse("abrí chat gpt", "es", final=True)

    assert partial.line == final.line == 'open_app "ChatGPT"'
