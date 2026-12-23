from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace

import pytest

from runtime.fast import WAIT
from tests.routing.test_menumarks import MenuReader, MarkRecorder
from tests.routing.test_routing import Commands, RulesOnlySession, button
from tests.routing.test_visible import sidebar


class LocalEncoder:
    cloud = False

    def __init__(self, scores: dict[str, float]) -> None:
        self.scores = scores
        self.queries: list[tuple[str, list[str]]] = []

    def similarities(self, command: str, labels: list[str]) -> list[float]:
        self.queries.append((command, labels))
        return [self.scores.get(label, 0.0) for label in labels]


@pytest.fixture
def live() -> Iterator[Commands]:
    commands = Commands()
    commands.cloud = RulesOnlySession(commands)
    try:
        yield commands
    finally:
        commands.close()


@pytest.mark.parametrize("text, code", [
    ("volvamos al hilo en el que anotamos nuestros egresos", "es"),
    ("open the one about expenses", "en"),
    ("ouvre le dossier des dépenses", "fr"),
])
def test_navigation_uses_meaning_across_languages(live: Commands, text: str, code: str) -> None:
    encoder = LocalEncoder({"Gastos mensuales": .51, "Registro": .21, "Enviar": .93})
    live.session.brain = encoder
    live.snapshot.add([sidebar("Registro", 4), sidebar("Gastos mensuales", 6), button("Enviar", 8)])
    result = live.finish(text, code)
    assert live.ex.lines == ["press #6"]
    assert not result.error and not result.cloud_calls
    assert [query for query, _ in encoder.queries] == [text, text.split()[-1]]
    assert all(labels == ["Registro", "Gastos mensuales"] for _, labels in encoder.queries)


@pytest.mark.parametrize("other", [.49, .53, float("nan")])
def test_uncertain_semantic_match_stops(live: Commands, other: float) -> None:
    live.session.brain = LocalEncoder({"Gastos mensuales": .53, "Costes": other})
    live.snapshot.add([sidebar("Gastos mensuales", 1), sidebar("Costes", 2)])
    result = live.finish("abrí el proyecto que trata de los egresos", "es")
    assert not live.ex.lines and result.error and not result.cloud_calls


@pytest.mark.parametrize("change", [{"secure": True}, {"offscreen": True}, {"enabled": False},
                                     {"leaves": "outside.example"}, {"handle": None}, {"seen": True}])
def test_ineligible_entries_never_enter_the_encoder(live: Commands, change: dict) -> None:
    encoder = LocalEncoder({"Gastos": .8})
    live.session.brain = encoder
    live.snapshot.add([replace(sidebar("Gastos", 1), **change), sidebar("Borradores", 2)])
    result = live.finish("volvamos al hilo en el que anotamos nuestros egresos", "es")
    assert not live.ex.lines and result.error
    assert all("Gastos" not in labels for _, labels in encoder.queries)


def test_no_crossing_into_a_site_for_a_relative_play_request(live: Commands) -> None:
    live.snapshot.add([button("Reproducir", 9)])
    text = "reproducí lo que tengo delante"
    partial, = live.router.parse(text, "es", final=False, quiet_ms=500)
    assert partial.status == WAIT and not partial.line
    result = live.finish(text, "es")
    assert live.ex.lines == ["press #9"] and not result.cloud_calls


@pytest.mark.parametrize("text, code", [
    ("reproducí el clip que dejé pausado", "es"),
    ("play the trailer in front of me", "en"),
    ("reproducí el audio que aparece a la izquierda", "es"),
])
def test_missing_relative_media_stays_local_with_no_planner(live: Commands, text: str, code: str) -> None:
    live.cloud = None
    step, = live.router.parse(text, code, final=True, site=live.site)
    assert step.control and not step.line and not step.follow
    result = live.finish(text, code)
    assert not live.ex.lines and result.error and not result.cloud_calls


def test_unlisted_system_indicator_is_draw_only(live: Commands) -> None:
    live.session = MenuReader(live)
    live.session.fields.update(AXIdentifier="com.apple.menuextra.other", AXDescription="Aurora Sync")
    live.ex = MarkRecorder(live)
    result = live.finish("point to the Aurora Sync indicator above this window", "en")
    assert not result.error and live.ex.frame == [1152, 0, 123, 28]
    assert live.ex.lines == ["draw arrow #1"] and not result.cloud_calls


def test_semantic_mark_compares_window_and_menu(live: Commands) -> None:
    live.session = MenuReader(live)
    live.session.brain = LocalEncoder({"clock": .52, "Ajustes": .1})
    live.snapshot.add([button("Ajustes", 9)])
    live.ex = MarkRecorder(live)
    report = live.finish("where do I check the time remaining today", "en")
    assert not report.error and live.ex.frame == [1152, 0, 123, 28]
    assert live.ex.lines == ["draw arrow #1"] and not report.cloud_calls


def test_generic_narrative_words_do_not_identify_a_destination(live: Commands) -> None:
    live.snapshot.add([sidebar("Estamos trabajando", 8)])
    report = live.finish("vamos al chat donde estamos trabajando en un video", "es")
    assert not live.ex.lines and report.error


def test_unmentioned_sibling_does_not_count_as_the_named_destination(live: Commands) -> None:
    live.snapshot.add([sidebar("Informe azul", 8)])
    report = live.finish("abrí el proyecto del informe rojo", "es")
    assert not live.ex.lines and report.error


def test_new_duplicate_after_comparison_cancels_the_press(live: Commands) -> None:
    class ChangingEncoder(LocalEncoder):
        def similarities(self, command: str, labels: list[str]) -> list[float]:
            live.snapshot = replace(live.snapshot, elements=[*live.snapshot.elements, sidebar("Boreal", 8)])
            return super().similarities(command, labels)

    live.session.brain = ChangingEncoder({"Boreal": .6})
    live.snapshot.add([sidebar("Boreal", 1)])
    result = live.finish("open the one about the northern lights", "en")
    assert result.error and not live.ex.lines


def test_semantic_navigation_cannot_use_a_cloud_encoder(live: Commands) -> None:
    class CloudEncoder(LocalEncoder):
        cloud = True

    encoder = CloudEncoder({"Finanzas": .7})
    live.session.brain = encoder
    live.snapshot.add([sidebar("Finanzas", 1)])
    report = live.finish("abrí el proyecto sobre egresos", "es")
    assert report.error and not live.ex.lines and not encoder.queries


def test_semantic_guess_must_survive_removing_the_command_frame(live: Commands) -> None:
    class ConflictingEncoder(LocalEncoder):
        def similarities(self, command: str, labels: list[str]) -> list[float]:
            return [.31, .22] if command.startswith("open") else [.25, .31]

    live.session.brain = ConflictingEncoder({})
    live.snapshot.add([sidebar("Design", 4), sidebar("Garden", 5)])
    report = live.finish("open the project about cooking", "en")
    assert not live.ex.lines and report.error
