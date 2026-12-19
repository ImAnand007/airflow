from urllib.parse import quote_plus

import pytest

from runtime.fast import BRAIN, READY, WAIT, Router


def router() -> Router:
    """Use no installed apps."""
    return Router(apps_index=lambda: {}, apps_resolve=lambda *args: None)


@pytest.mark.parametrize("language,command,subject", [
    ("es", "busca un video de GTA seis", "GTA seis"),
    ("es", "buscar un vídeo sobre GTA 6", "GTA 6"),
    ("es", "buscame un video de GTA 6 en YouTube", "GTA 6"),
    ("es", "buscá en YouTube un video de De música ligera", "De música ligera"),
    ("es", "buscá videos de cocina en casa en YouTube", "cocina en casa"),
    ("es", "buscá un video de La Renga", "La Renga"),
    ("en", "find me a video of The Who", "The Who"),
    ("en", "search YouTube for a video about GTA six", "GTA six"),
    ("en", "find videos of Life on Mars on YouTube", "Life on Mars"),
])
def test_video_search_uses_subject_without_starting_playback(language: str, command: str, subject: str) -> None:
    step, = router().parse(command, language, final=True)
    assert step.status == READY
    assert step.line == f'open_url "https://www.youtube.com/results?search_query={quote_plus(subject)}"'
    assert step.follow == 0


def test_named_site_wins_over_front_site_and_video_default() -> None:
    step, = router().parse("buscá un video de jazz en Google", "es", final=True, site="https://www.youtube.com")
    assert step.line == 'open_url "https://www.google.com/search?q=jazz"'


def test_partial_and_incomplete_requests_do_not_search_for_a_prefix() -> None:
    for final, expected in ((False, WAIT), (True, BRAIN)):
        step, = router().parse("buscá un video de", "es", final=final)
        assert (step.status, step.line) == (expected, None)


def test_video_inside_subject_and_title_prepositions_are_preserved() -> None:
    for text, query in (("buscá De música ligera", "De música ligera"),
                        ("buscá edición de video en casa", "edición de video en casa")):
        step, = router().parse(text, "es", final=True, site="https://www.youtube.com")
        assert step.line == f'open_url "https://www.youtube.com/results?search_query={quote_plus(query)}"'


def test_explicit_play_still_plays_first_result() -> None:
    step, = router().parse("poneme un video de GTA seis", "es", final=True)
    assert step.line == 'open_url "https://www.youtube.com/results?search_query=GTA+seis"'
    assert step.follow == 1


@pytest.mark.parametrize("language,request_text", [
    ("es", "¿Podés buscar un video que explique las mareas?"),
    ("es", "Quiero buscar un video de YouTube sobre las mareas"),
    ("es", "buscá un video en YouTube sobre las mareas"),
    ("es", "encontrá un video acerca de las mareas"),
    ("en", "Could you find a video explaining las mareas"),
    ("en", "I want to find a video on YouTube about las mareas"),
])
def test_indirect_search_keeps_the_complete_subject(language: str, request_text: str) -> None:
    step, = router().parse(request_text, language, final=True)
    assert step.line == 'open_url "https://www.youtube.com/results?search_query=las+mareas"'
    assert not step.follow


def test_asking_how_to_search_is_not_a_search_request() -> None:
    step, = router().parse("¿Cómo puedo buscar un video sobre trenes?", "es", final=True)
    assert not step.line
