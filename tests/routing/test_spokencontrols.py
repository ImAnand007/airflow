from __future__ import annotations

from collections.abc import Iterator

import pytest

from runtime.fast import BRAIN, READY, Router

from tests.routing.test_routing import Commands, VIDEO, button


@pytest.fixture
def commands() -> Iterator[Commands]:
    live = Commands()
    try:
        yield live
    finally:
        live.close()


def _catalog_router() -> Router:
    """The real catalogue, with no app on this Mac and no fuzzy fallback to one."""
    return Router(apps_index=lambda: {}, apps_resolve=lambda *args, **kwargs: None)


def test_fullscreen_is_pressed_once_when_the_partial_and_the_final_name_it_differently(commands: Commands) -> None:
    commands.site = commands.page = VIDEO
    commands.update("full screen", "en")

    commands.finish("go full screen", "en")

    assert commands.ex.lines == ["key player.fullscreen"]


def test_two_spellings_of_fullscreen_in_one_request_are_pressed_once(commands: Commands) -> None:
    commands.site = commands.page = VIDEO

    commands.finish("full screen and go full screen", "en")

    assert commands.ex.lines == ["key player.fullscreen"]


def test_a_request_that_enters_and_leaves_fullscreen_presses_both(commands: Commands) -> None:
    commands.site = commands.page = VIDEO

    commands.finish("exit full screen and full screen", "en")

    assert commands.ex.lines == ["key player.windowed", "key player.fullscreen"]


def test_dale_play_presses_a_visible_button_named_in_another_language(commands: Commands) -> None:
    commands.snapshot.add([button("Play")])

    commands.finish("dale play", "es")

    assert commands.ex.lines == ["press #1"]


def test_play_presses_a_visible_button_labelled_in_spanish(commands: Commands) -> None:
    commands.snapshot.add([button("Jugar")])

    commands.finish("play", "en")

    assert commands.ex.lines == ["press #1"]


def test_a_cross_close_control_is_pressed_from_a_press_verb(commands: Commands) -> None:
    commands.snapshot.add([button("×")])

    commands.finish("tocá la cruz", "es")

    assert commands.ex.lines == ["press #1"]


@pytest.mark.parametrize("language, phrase", [("es", "andá a chess.com"), ("en", "go to chess.com")])
def test_a_site_named_by_its_domain_opens_the_site(language: str, phrase: str) -> None:
    step, = _catalog_router().parse(phrase, language, final=True)

    assert step.status == READY
    assert step.line is not None and "chess.com" in step.line


@pytest.mark.parametrize("language, phrase", [("es", "andá a chef"), ("en", "go to chef")])
def test_a_misheard_site_name_is_never_taken_for_a_domain(language: str, phrase: str) -> None:
    step, = _catalog_router().parse(phrase, language, final=True)

    assert step.status == BRAIN
    assert step.line is None


def test_the_speech_bias_carries_the_site_domain_and_not_the_bare_word() -> None:
    from transcription.bias import words_for

    words = words_for("es", apps=[])

    assert "chess.com" in words and "chess com" in words
    assert "chess" not in words
