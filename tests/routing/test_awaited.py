from __future__ import annotations

import pytest

from runtime.awaited import STAY_ON_WATCH, depends_on_a_condition, hint, is_live
from runtime.live import LiveCommand
from runtime.request import user_message
from tests.routing.test_activity_routing import _router
from tests.support.live_fakes import FakeExecutor, FakeSession, screen as screen


@pytest.mark.parametrize(("request_text", "language"), [
    ("If Samir declines, page the backup", "en"), ("once each window shows Open, give it a bypass", "en"),
    ("buy as soon as it goes above 28.90", "en"), ("keep an eye on it until she answers", "en"),
    ("apenas termine la descarga, avisame", "es"), ("si sube de 28,90 comprá", "es"),
    ("avisame cuando conteste", "es"), ("esperá hasta que termine", "es"), ("después de que cargue apretá enviar", "es"),
    ("en cuanto termine cerralo", "es"), ("if it ends close it", "es"),
])
def test_a_request_with_a_condition_or_a_time_is_told_how_to_wait_after_the_command(request_text: str,
                                                                                 language: str) -> None:
    message = user_message(language, request_text, None, [], cloud=True)

    assert message.index(request_text) < message.index(STAY_ON_WATCH)
    assert 'wait "what you wait for"' in STAY_ON_WATCH.replace("\\", "") and "wait #N x y" in STAY_ON_WATCH
    assert "wait words " in STAY_ON_WATCH and "wait gone " in STAY_ON_WATCH and "wait enabled " in STAY_ON_WATCH


@pytest.mark.parametrize(("request_text", "language"), [
    ("open the settings", "en"), ("play some music", "en"), ("abrí Spotify", "es"), ("sí, mandalo", "es"),
    ("decime cuándo se abrió el incidente", "es"), ("bajá el volumen", "es"),
])
def test_a_request_with_none_of_those_words_is_told_nothing_more(request_text: str, language: str) -> None:
    assert hint(request_text, language) == ""
    assert STAY_ON_WATCH not in user_message(language, request_text, None, [], cloud=True)


@pytest.mark.parametrize(("request_text", "language"), [
    ("If Samir declines, page the backup", "en"), ("avisame cuando conteste", "es"),
])
def test_a_planner_on_this_mac_whose_wait_ends_its_turn_is_not_told_to_stay_on_watch(request_text: str,
                                                                                   language: str) -> None:
    assert STAY_ON_WATCH not in user_message(language, request_text, None, [], cloud=False)


@pytest.mark.parametrize(("request_text", "language"), [
    ("subí apenas un poco el volumen", "es"), ("bajá apenas el brillo", "es"), ("sí, apretá aceptar", "es"),
    ("press the button after Save", "en"), ("apretá si", "es"), ("elegí la respuesta si", "es"), ("press If", "en"),
])
def test_a_word_that_is_no_condition_does_not_keep_the_choice_from_the_selector(request_text: str, language: str) -> None:
    assert not depends_on_a_condition(request_text, language)


@pytest.mark.parametrize("request_text", [
    "hacé clic en omitir anuncio apenas aparezca", "apretá comprar apenas baje", "tocá aceptar apenas termine"])
def test_a_condition_of_several_words_may_end_the_request(request_text: str) -> None:
    assert depends_on_a_condition(request_text, "es")


def _finish(request_text: str, language: str) -> tuple[FakeSession, FakeSession, FakeExecutor]:
    local, cloud, executor = FakeSession(), FakeSession(), FakeExecutor()
    live = LiveCommand(local, executor, router=_router(), log=lambda *_: None, cloud=cloud)
    try:
        live.finish(request_text, language)
    finally:
        live.close()

    return local, cloud, executor


@pytest.mark.parametrize(("request_text", "language"), [
    ("si sube de 28,90 comprá", "es"), ("press buy if it drops below 20", "en"),
    ("if the light goes green press go", "en"), ("apretá pausa apenas termine el tema", "es"),
])
def test_a_short_request_with_a_condition_is_planned_whole_instead_of_pressing_what_it_names(request_text: str,
                                                                                         language: str) -> None:
    local, cloud, executor = _finish(request_text, language)

    assert len(cloud.calls) == 1 and local.calls == [] and executor.ran == []


@pytest.mark.parametrize(("request_text", "language"), [("apretá si", "es"), ("press If", "en")])
def test_a_control_named_by_the_last_word_is_still_one_step_for_the_selector(request_text: str, language: str) -> None:
    router = _router()

    assert not router.is_task(router.parse(request_text, language, final=True), request_text, language)


@pytest.mark.parametrize(("language", "request_text", "expected"), [
    ("es", "abrí el correo si podés", False), ("es", "cuando puedas abrí Spotify", False),
    ("en", "open the mail if you can", False), ("es", "agendá una reunión a las 15:30", False),
    ("en", "open notes and write hello", False), ("es", "si llega un mail de Ana abrilo", True),
    ("es", "si podés, avisame cuando termine la descarga", True), ("en", "book it by 5:30 pm", True),
    ("es", "comprá las entradas antes de las 20:00", True), ("en", "stand by me", False)])
def test_a_request_is_live_when_it_waits_for_something_or_has_an_hour_as_its_limit(
        language: str, request_text: str, expected: bool) -> None:
    assert is_live(request_text, language) is expected
