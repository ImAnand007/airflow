from urllib.parse import quote_plus

import pytest

from runtime.fast import BRAIN, READY, Router


class FakeHosts:
    def index(self) -> dict[str, str]:
        return {"music": "/Fixture/Music.app", "notes": "/Fixture/Notes.app"}

    def resolve(self, name: str, cutoff: float = 0.72, prefix: bool = True) -> None:
        return None

    def browser(self) -> None:
        return None


def rules(language: str) -> Router:
    hosts = FakeHosts()
    router = Router(apps_index=hosts.index, apps_resolve=hosts.resolve)
    router.browser_path = hosts.browser
    router.pack(language).folders.clear()

    return router


def youtube(query: str) -> str:
    return f'open_url "https://www.youtube.com/results?search_query={quote_plus(query)}"'


@pytest.mark.parametrize("language, command, query", [
    ("en", "Could you play the Aurora Foghorn trailer on YouTube", "Aurora Foghorn"),
    ("en", "Go ahead and play me a video about lighthouse keepers on YouTube", "lighthouse keepers"),
    ("en", "I want you to put on a video of midnight sled dogs on YouTube", "midnight sled dogs"),
    ("es", "¿Podrías poner el tráiler de Estación Aurora en YouTube?", "Estación Aurora"),
    ("es", "Dale, hacéme el favor de poner Banda Horizonte en YouTube", "Banda Horizonte"),
    ("es", "Che, poné en YouTube un video de mariposas nocturnas", "mariposas nocturnas"),
])
def test_bilingual_playback_requests_open_the_first_youtube_result(language: str, command: str, query: str) -> None:
    step, = rules(language).parse(command, language, final=True)

    assert (step.status, step.line, step.follow) == (READY, youtube(query), 1)


@pytest.mark.parametrize("language, command, query", [
    ("en", "I need to search for a video about migrating cranes", "migrating cranes"),
    ("en", "On YouTube search for the history of glassblowing", "the history of glassblowing"),
    ("en", "Find me a video about how bread rises", "how bread rises"),
    ("en", "What makes thunder, look it up on YouTube", "What makes thunder"),
    ("es", "En YouTube buscá un video sobre la historia del barro", "la historia del barro"),
    ("es", "necesito buscar un video sobre relojes de sol", "relojes de sol"),
    ("es", "Podés encontrar un video que explique cómo se forman las olas", "cómo se forman las olas"),
    ("es", "Quiero saber por qué el cielo es azul, buscalo en YouTube", "por qué el cielo es azul"),
])
def test_bilingual_video_searches_open_youtube_without_autoplay(language: str, command: str, query: str) -> None:
    step, = rules(language).parse(command, language, final=True)

    assert (step.status, step.intent, step.line, step.follow) == (READY, "search", youtube(query), 0)


@pytest.mark.parametrize("language, command, query", [
    ("en", "Search YouTube for the history of tea", "the history of tea"),
    ("en", "search for a video about editing black and white photos", "editing black and white photos"),
    ("es", "buscá en YouTube los cinco faros del sur", "los cinco faros del sur"),
    ("es", "buscá un video sobre cómo mezclar agua y arena", "cómo mezclar agua y arena"),
    ("es", "En YouTube buscá un video del faro de Punta Mogotes", "el faro de Punta Mogotes"),
])
def test_video_queries_keep_articles_and_conjunctions_in_the_subject(language: str, command: str, query: str) -> None:
    step, = rules(language).parse(command, language, final=True)

    assert (step.status, step.line) == (READY, youtube(query))


@pytest.mark.parametrize("language, command, expected", [
    ("en", "open YouTube", 'open_url "https://www.youtube.com"'),
    ("en", "play music", 'open_app "Music"'),
    ("en", "put the window on the left", "window left"),
    ("en", "search for flights to Bariloche", 'open_url "https://www.google.com/search?q=flights+to+Bariloche"'),
    ("es", "Quiero ver YouTube", 'open_url "https://www.youtube.com"'),
    ("es", "poné la ventana a la izquierda", "window left"),
    ("es", "buscá pasajes a Bariloche", 'open_url "https://www.google.com/search?q=pasajes+a+Bariloche"'),
])
def test_media_rules_do_not_hijack_unrelated_or_generic_commands(language: str, command: str, expected: str) -> None:
    step, = rules(language).parse(command, language, final=True)

    assert (step.status, step.line) == (READY, expected)


@pytest.mark.parametrize("language, command", [
    ("en", "play"),
    ("en", "play the first one"),
    ("en", "put the scissors on the desk"),
    ("en", "delete a video on YouTube"),
    ("en", "send a video about dolphins on YouTube"),
    ("es", "Poné el primero"),
    ("es", "poné el cable sobre la mesa"),
    ("es", "borrá un video de YouTube"),
    ("es", "mandá un video sobre delfines en YouTube"),
])
def test_bare_or_risky_requests_never_become_a_safe_playback_line(language: str, command: str) -> None:
    step, = rules(language).parse(command, language, final=True)

    assert step.status == BRAIN and step.line is None
