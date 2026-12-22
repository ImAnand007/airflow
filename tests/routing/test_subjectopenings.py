import pytest

from runtime.fast import BRAIN, READY, Router

GOOGLE = "https://www.google.com/search?q="
SPOTIFY = "https://open.spotify.com/search/"
YOUTUBE = "https://www.youtube.com/results?search_query="


def _lines(request: str, language: str) -> list[tuple[str, str | None]]:
    router = Router(apps_index=lambda: {}, apps_resolve=lambda *names, **options: None, is_folder=lambda path: False)
    router.browser_path = lambda: None

    return [(step.status, step.line) for step in router.parse(request, language, final=True)]


@pytest.mark.parametrize(("request_text", "language", "address"), [
    ("google first president of the United States", "en", GOOGLE + "first+president+of+the+United+States"),
    ("search for first aid classes", "en", GOOGLE + "first+aid+classes"),
    ("search for first aid on YouTube", "en", YOUTUBE + "first+aid"),
    ("search YouTube for hey jude", "en", YOUTUBE + "hey+jude"),
    ("play hey jude on spotify", "en", SPOTIFY + "hey+jude"),
    ("play okay computer on spotify", "en", SPOTIFY + "okay+computer"),
    ("play come on eileen on YouTube", "en", YOUTUBE + "come+on+eileen"),
    ("buscá primera dama argentina", "es", GOOGLE + "primera+dama+argentina"),
    ("buscá primer presidente argentino en YouTube", "es", YOUTUBE + "primer+presidente+argentino"),
    ("buscá primero de mayo", "es", GOOGLE + "primero+de+mayo"),
    ("buscá che guevara", "es", GOOGLE + "che+guevara"),
])
def test_the_first_word_of_a_subject_is_kept(request_text: str, language: str, address: str) -> None:
    assert _lines(request_text, language) == [(READY, f'open_url "{address}"')]


@pytest.mark.parametrize(("request_text", "language", "address"), [
    ("search for please cats", "en", GOOGLE + "cats"),
    ("search for uh hey jude", "en", GOOGLE + "hey+jude"),
    ("search for cats please", "en", GOOGLE + "cats"),
    ("search for cats first", "en", GOOGLE + "cats"),
    ("find first the cheapest flight to Rome", "en", GOOGLE + "cheapest+flight+to+Rome"),
    ("search for okay uh cats", "en", GOOGLE + "cats"),
    ("search first on YouTube for cats", "en", YOUTUBE + "cats"),
    ("first search for cats", "en", GOOGLE + "cats"),
    ("hey google cats", "en", GOOGLE + "cats"),
    ("buscá por favor gatos", "es", GOOGLE + "gatos"),
    ("buscá primero vuelos a Roma", "es", GOOGLE + "vuelos+a+Roma"),
    ("buscá primero en YouTube gatos", "es", YOUTUBE + "gatos"),
    ("buscá che un hotel", "es", GOOGLE + "hotel"),
])
def test_a_courtesy_or_an_order_word_is_still_left_out(request_text: str, language: str, address: str) -> None:
    assert _lines(request_text, language) == [(READY, f'open_url "{address}"')]


@pytest.mark.parametrize(("request_text", "language"), [
    ("search for okay that", "en"),
    ("google first this song", "en"),
    ("buscá primero eso", "es"),
])
def test_a_filler_before_a_pointing_word_still_leaves_the_subject_to_the_context(
        request_text: str, language: str) -> None:
    assert _lines(request_text, language) == [(BRAIN, None)]
