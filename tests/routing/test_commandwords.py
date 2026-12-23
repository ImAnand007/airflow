from __future__ import annotations

import pytest

from runtime import commandwords
from runtime.fast import BRAIN, READY, WAIT, Router, Step
from runtime.spokenpattern import every_wording, parse, reach

APPS = {name: f"/Example/{path}.app" for name, path in (
    ("notes", "Notes"), ("notas", "Notes"), ("spotify", "Spotify"), ("safari", "Safari"), ("music", "Music"),
    ("música", "Music"), ("musica", "Music"))}
PAGE = "https://www.example.org/reader"


def _router() -> Router:
    return Router(apps_index=lambda: APPS, apps_resolve=lambda *_, **__: None, is_folder=lambda _: True)


def _steps(text: str, code: str, **heard: object) -> list[Step]:
    return _router().parse(text, code, **{"final": True, **heard})


def _lines(text: str, code: str, site: str | None = None) -> list[tuple[str, ...]]:
    return [step.recipe or ((step.line,) if step.line else ()) for step in _steps(text, code, site=site)]


def test_a_pattern_knows_what_it_matches_and_whether_more_words_could_follow() -> None:
    def split(text: str) -> tuple[str, ...]:
        return tuple(text.split())

    pattern = parse("<close> [this|that] (tab|side window)", {"close": (("close",), ("shut", "down"))}, split)

    assert reach(pattern, ("shut", "down", "tab")).ends == {3}
    assert reach(pattern, ("close", "that", "side", "window")).ends == {4}
    assert reach(pattern, ("close", "this")).can_go_on and reach(pattern, ("shut",)).can_go_on
    assert not reach(pattern, ("close", "door")).ends


@pytest.mark.parametrize("pattern", ["close (tab", "close tab]", "<nothing> tab", "close | tab"])
def test_a_pattern_written_wrong_is_refused_when_it_is_read(pattern: str) -> None:
    with pytest.raises(ValueError):
        parse(pattern, {}, lambda text: tuple(text.split()))


def test_a_recipe_phrase_with_groups_stands_for_every_wording() -> None:
    assert every_wording("find {text} on (this|the) page") == ["find {text} on this page", "find {text} on the page"]
    assert every_wording("new note") == ["new note"]


@pytest.mark.parametrize(("text", "code", "lines"), [
    ("che, cerrame esta pestaña por favor", "es", ("tab close",)),
    ("podés abrir una pestaña nueva", "es", ("tab new",)),
    ("deshacé lo último", "es", ("key cmd+z",)),
    ("subile un poquito el brillo a la pantalla", "es", ("key brightnessup", "key brightnessup")),
    ("could you please close this tab", "en", ("tab close",)),
    ("turn the brightness down a little", "en", ("key brightnessdown", "key brightnessdown")),
    ("undo that", "en", ("key cmd+z",)),
])
def test_an_everyday_command_is_known_with_the_courtesy_around_it(text: str, code: str, lines: tuple[str, ...]) -> None:
    assert _lines(text, code) == [lines]


@pytest.mark.parametrize(("text", "code"), [
    ("cerrá la pestaña de youtube", "es"), ("cerrá todas las pestañas", "es"), ("copiá el segundo párrafo", "es"),
    ("abrí la ventana nueva", "es"), ("subí el volumen al cuarenta por ciento", "es"),
    ("close the tab on the left side of the screen", "en"), ("open the new window", "en"),
    ("save the document as final report", "en"), ("undo everything since this morning", "en"),
])
def test_a_command_with_anything_more_is_left_to_a_model(text: str, code: str) -> None:
    assert all(step.status == BRAIN and not step.recipe for step in _steps(text, code))


def test_the_window_of_a_page_is_closed_whole_and_not_only_its_tab() -> None:
    dialog, = _steps("close the window please", "en")

    assert dialog.control is not None and dialog.recipe == ("key cmd+w",)      # unless a button on it says so
    assert _lines("cerrá la ventana", "es") == [("key cmd+w",)]
    assert _lines("cerrá la ventana", "es", PAGE) == [("key cmd+shift+w",)]


def test_a_command_of_the_other_place_is_left_to_a_model() -> None:
    assert _lines("guardá", "es") == [("key cmd+s",)] and _lines("guardá", "es", PAGE) == [()]
    assert _lines("reload the page", "en", PAGE) == [("key cmd+r",)] and _lines("reload the page", "en") == [()]


def test_words_that_could_become_another_command_wait_for_a_longer_pause() -> None:
    assert [step.status for step in _steps("bajá un poco", "es", final=False)] == [WAIT]
    assert [step.status for step in _steps("bajá un poco", "es", final=False, quiet_ms=160)] == [WAIT]
    assert [step.line for step in _steps("bajá un poco", "es", final=False, quiet_ms=240)] == ["scroll down"]
    assert commandwords.grown_close_ms() == 240


def test_only_what_costs_nothing_to_take_back_may_run_before_the_end() -> None:
    def is_early(text: str, code: str) -> bool:
        return _steps(text, code, final=False, quiet_ms=240)[0].is_early

    assert is_early("turn it up", "en") and is_early("new tab", "en")
    assert not is_early("close the tab", "en") and not is_early("pegá", "es")


@pytest.mark.parametrize(("text", "code", "line"), [
    ("pasá a Spotify", "es", 'open_app "Spotify"'), ("volvé a las notas", "es", 'open_app "Notes"'),
    ("poné Netflix", "es", 'open_url "https://www.netflix.com"'), ("switch over to Notes", "en", 'open_app "Notes"'),
    ("can you go back to Spotify", "en", 'open_app "Spotify"'), ("I need Notes", "en", 'open_app "Notes"'),
])
def test_an_app_or_a_site_named_whole_is_switched_to(text: str, code: str, line: str) -> None:
    assert _lines(text, code) == [(line,)]


@pytest.mark.parametrize(("text", "code"), [
    ("pasá a la siguiente fase", "es"), ("poné música", "es"), ("pasá a Spotifi", "es"), ("switch to the other one", "en"),
])
def test_a_name_that_is_not_there_letter_by_letter_is_never_switched_to(text: str, code: str) -> None:
    assert not any(line.startswith("open_") for lines in _lines(text, code) for line in lines if "Music" not in line)


def test_an_app_is_closed_by_its_name_and_a_browser_with_its_windows_is_not() -> None:
    assert _lines("cerrá Spotify", "es") == [('open_app "Spotify"', "key cmd+q")]
    assert _lines("quit Notes please", "en") == [('open_app "Notes"', "key cmd+q")]
    assert _lines("close Safari", "en") == [()]


def test_the_page_is_searched_for_a_word_and_never_for_a_thing_to_find_on_it() -> None:
    assert _lines("buscá harina en esta página", "es") == [("key cmd+f", 'type "harina"', "key enter")]
    assert _lines("search the page for yeast", "en") == [("key cmd+f", 'type "yeast"', "key enter")]
    assert not any("cmd+f" in line for lines in _lines("find the cheapest one on this page", "en") for line in lines)


def test_a_new_tab_leaves_the_page_that_was_searched() -> None:
    video_site = "https://www.youtube.com/results?search_query=x"

    assert _lines("open a new tab and search for bread", "en", video_site) == [
        ("tab new",), ('open_url "https://www.google.com/search?q=bread"',)]


def test_a_place_said_after_a_whole_command_is_not_pressed() -> None:
    step, = _steps("take a screenshot of the second result", "en")

    assert (step.status, step.ordinal, step.recipe) == (BRAIN, 0, ())


def test_a_word_of_a_search_is_not_a_command() -> None:
    assert _lines("buscá canciones de amor y silencio", "es") == [
        ('open_url "https://www.google.com/search?q=canciones+de+amor+y+silencio"',)]


def test_only_a_step_that_is_ready_tells_what_it_runs() -> None:
    known, unknown = _steps("undo", "en")[0], _steps("do a cartwheel", "en")[0]

    assert (known.status, known.outcome) == (READY, "@recipe key cmd+z") and unknown.outcome is None


@pytest.mark.parametrize(("text", "line"), [
    ("cerrame la pestaña", "tab close"), ("cerrarla pestaña", "tab close"), ("deshacelo", "key cmd+z"),
    ("ponela en pantalla completa", "key ctrl+cmd+f"), ("copialo", "copy"),
])
def test_a_verb_counts_with_a_pronoun_joined_to_its_end(text: str, line: str) -> None:
    assert _lines(text, "es") == [(line,)]


def test_a_video_page_is_asked_for_its_own_control_and_nothing_else_is() -> None:
    video = "https://www.youtube.com/watch?v=abc"

    assert _lines("fast forward a bit", "en", video) == [("key player.forward",)]
    assert _lines("stop the video for a sec", "en", video) == [("key player.pause",)]
    assert _lines("stop the video for a sec", "en") == [("key playpause",)]
    assert _lines("fast forward a bit", "en", PAGE) == [()]


@pytest.mark.parametrize("text", ["play something calm", "play the one from yesterday", "put on the video i saw",
                                  "play the shorter one", "play the saddest song"])
def test_a_song_or_a_video_told_and_not_named_is_left_to_a_model(text: str) -> None:
    assert _lines(text, "en") == [()]


@pytest.mark.parametrize(("text", "code", "address"), [
    ("go to bbc dot co dot uk", "en", "https://bbc.co.uk"),
    ("andá a ejemplo punto com punto ar", "es", "https://ejemplo.com.ar"),
    ("open youtube dot com", "en", "https://www.youtube.com"),
])
def test_an_address_spelled_out_is_gone_to_whole(text: str, code: str, address: str) -> None:
    assert _lines(text, code) == [(f'open_url "{address}"',)]


def test_a_verb_that_means_other_things_needs_its_particle_to_switch() -> None:
    assert _lines("change monday to tuesday everywhere", "en") == [()]
    assert not any(line.startswith("open_") for lines in _lines("cambiá notas por apuntes", "es") for line in lines)
