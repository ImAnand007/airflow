from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace

import pytest

from runtime.fast import WAIT
from runtime.snapshot import Element
from tests.routing.test_routing import Commands, button


@pytest.fixture
def live() -> Iterator[Commands]:
    commands = Commands()
    try:
        yield commands
    finally:
        commands.close()


@pytest.mark.parametrize("code, text", [
    ("es", "reproducir video"), ("es", "reproducir el video que está en pantalla"),
    ("es", "reproducí el vídeo"), ("es", "reproduce este video"), ("es", "dale play al video"),
    ("en", "play the video on screen"), ("en", "play this video"), ("en", "play video"),
    ("pt", "reproduzir o vídeo na tela"), ("fr", "lance la vidéo à l'écran"),
])
def test_visible_playback_stays_in_the_window(live: Commands, code: str, text: str) -> None:
    live.snapshot.add([button("Play video", 7), button("Jugar", 8), button("Play next video", 9)])
    step, = live.router.parse(text, code, final=False, quiet_ms=500)
    assert step.status == WAIT and not step.line

    report = live.finish(text, code)
    assert live.ex.lines == ["press #7"]
    assert not report.cloud_calls and not report.brain_calls and not report.error


@pytest.mark.parametrize("label", ["Play", "Reproducir", "Reproducir video", "Play (k)", "▶"])
def test_native_media_control_uses_the_current_window(live: Commands, label: str) -> None:
    live.page = None
    live.snapshot.app = {"pid": 71, "bundle_id": "test.local"}
    live.snapshot.add([replace(button(label, 5), in_web=False)])
    live.finish("reproducir el video que está en pantalla", "es")
    assert live.ex.lines == ["press #5"]


@pytest.mark.parametrize("labels", [[], ["Play", "Play"], ["Pause"], ["Jugar"], ["Play next"]])
def test_missing_or_ambiguous_media_never_opens_a_site(live: Commands, labels: list[str]) -> None:
    live.snapshot.add([button(label, index) for index, label in enumerate(labels, 1)])
    live.snapshot.add([replace(button("Play", 10), offscreen=True), replace(button("Play", 11), enabled=False)])
    report = live.finish("reproducir video", "es")
    assert not live.ex.lines and report.error


def test_a_named_subject_remains_a_search(live: Commands) -> None:
    step, = live.router.parse("reproducir un video de jazz en YouTube", "es", final=True)
    assert step.line and "search_query=jazz" in step.line and step.follow == 1


def test_a_negated_play_request_never_presses(live: Commands) -> None:
    live.snapshot.add([button("Play")])
    live.finish("no reproduzcas el video que está en pantalla", "es")
    assert not live.ex.lines


def sidebar(label: str, index: int) -> Element:
    return Element(index, "AXLink", "link", label, in_web=True, region="navigation",
                   handle=object(), frame=[10, 70, 120, 30])


@pytest.mark.parametrize("code, text, title", [
    ("es", "vamos al chat donde estamos trabajando en un video", "Crear video"),
    ("es", "llevame al chat sobre el informe", "Redactar informe"),
    ("es", "abrí la conversación de las vacaciones", "Vacaciones en julio"),
    ("en", "go to the chat where we are working on a video", "Create video"),
    ("en", "open the project about maps", "City maps"),
])
def test_navigate_by_topic_uses_a_unique_visible_entry(live: Commands, code: str, text: str, title: str) -> None:
    live.snapshot.add([sidebar(title, 7), sidebar("Other", 8), button(title, 10)])
    report = live.finish(text, code)
    assert live.ex.lines == ["press #7"]
    assert not report.cloud_calls and not report.error


@pytest.mark.parametrize("role, kind", [("AXRow", "row"), ("AXCell", "cell")])
def test_native_topic_selects_a_row(live: Commands, role: str, kind: str) -> None:
    live.page = None
    live.snapshot.add([replace(sidebar("Crear vídeo", 4), role=role, kind=kind, region="", in_web=False)])
    live.finish("vamos al chat donde estamos trabajando en un video", "es")
    assert live.ex.lines == ["press #4"]


@pytest.mark.parametrize("entries", [[], [sidebar("Crear video", 4), sidebar("Otro video", 5)],
                                     [replace(sidebar("Crear video", 6), offscreen=True)],
                                     [replace(sidebar("Crear video", 7), leaves="example.org")],
                                     [sidebar("Videojuegos", 8)], [button("Crear video")]])
def test_no_topic_guess_on_ambiguous_or_unrelated_controls(live: Commands, entries: list[Element]) -> None:
    live.snapshot.add(entries)
    report = live.finish("vamos al chat donde estamos trabajando en un video", "es")
    assert not live.ex.lines and report.error


def test_an_earlier_media_clause_is_not_dispatched_as_a_search(live: Commands) -> None:
    steps = live.router.parse("reproducir video y abrir notas", "es", final=True)
    assert len(steps) == 2 and steps[0].control and not steps[0].line


def test_a_sidebar_group_can_identify_native_navigation(live: Commands) -> None:
    from runtime.axtree import _window_read

    tree = {"role": "AXWindow", "children": [
        {"role": "AXGroup", "subrole": "AXSidebar", "children": [
            {"role": "AXButton", "title": "Crear video", "_ax": "item", "frame": [16, 250, 140, 26]},
        ]},
        {"role": "AXButton", "title": "Crear video", "_ax": "unrelated", "frame": [600, 300, 64, 25]},
    ]}
    live.snapshot.add(_window_read(tree, 0).elements)
    live.finish("vamos al chat donde estamos trabajando en un video", "es")
    assert live.ex.lines == ["press #1"]


@pytest.mark.parametrize("text", ["reproducí el video que ves en pantalla", "reproducí el video de acá",
                                  "reproducime el video de la pantalla", "poné el video que se ve en la pantalla"])
def test_visible_phrasings_have_no_search_fallback(live: Commands, text: str) -> None:
    step, = live.router.parse(text, "es", final=True)
    assert step.control and not step.line and not step.follow


def test_parenthetical_descriptions_are_not_keyboard_shortcuts(live: Commands) -> None:
    live.snapshot.add([button("Play (ad)")])
    report = live.finish("play this video", "en")
    assert not live.ex.lines and report.error


@pytest.mark.parametrize(("code", "text"), [
    ("es", "abrí una pestaña nueva"), ("es", "abrí una nueva pestaña"), ("en", "open a new tab")])
def test_a_new_tab_is_opened_and_not_looked_for_on_screen(live: Commands, code: str, text: str) -> None:
    step, = live.router.parse(text, code, final=True)

    assert step.recipe == ("tab new",)


@pytest.mark.parametrize(("code", "text"), [
    ("es", "abrí chat gpt"), ("es", "andá a chat gpt, por favor"), ("es", "abrí chat yipití"),
    ("en", "open chat gpt"), ("en", "open the chat gpt app")])
def test_a_site_named_like_a_chat_is_opened_and_not_looked_for_on_screen(live: Commands, code: str, text: str) -> None:
    step, = live.router.parse(text, code, final=True)

    assert (step.control, step.line) == (None, 'open_url "https://chatgpt.com"')


@pytest.mark.parametrize(("code", "text"), [
    ("es", "abrí el chat de gpt"), ("es", "abrí el chat gpt cuatro"), ("es", "abrí el chat Juan"),
    ("en", "open the chat about gpt")])
def test_a_chat_with_a_topic_is_still_looked_for_on_screen(live: Commands, code: str, text: str) -> None:
    step, = live.router.parse(text, code, final=True)

    assert step.control and not step.line
