from urllib.parse import quote_plus

import pytest

from runtime.fast import READY, Router


def router() -> Router:
    """A router on fake apps and no browser lookup."""
    rules = Router(apps_index=lambda: {}, apps_resolve=lambda *args: None)
    rules.browser_path = lambda: None

    return rules


def google_search(query: str) -> str:
    return f'open_url "https://www.google.com/search?q={quote_plus(query)}"'


def youtube_search(query: str) -> str:
    return f'open_url "https://www.youtube.com/results?search_query={quote_plus(query)}"'


@pytest.mark.parametrize("language,command,query", [
    ("es", "buscá un video de jazz en Google", "jazz"),
    ("en", "find a video of jazz on Google", "jazz"),
])
def test_named_site_at_the_end_wins_over_the_video_default(language: str, command: str, query: str) -> None:
    step, = router().parse(command, language, final=True)

    assert (step.status, step.line, step.follow) == (READY, google_search(query), 0)


@pytest.mark.parametrize("front_site", ["https://www.reddit.com", "https://www.wikipedia.org"])
def test_named_site_at_the_end_wins_over_the_front_site(front_site: str) -> None:
    step, = router().parse("buscá un video de jazz en Google", "es", final=True, site=front_site)

    assert (step.status, step.line) == (READY, google_search("jazz"))


def test_named_site_at_the_end_wins_for_play_requests() -> None:
    step, = router().parse("poneme un video de jazz en Google", "es", final=True)

    assert (step.status, step.line, step.follow) == (READY, google_search("jazz"), 1)


@pytest.mark.parametrize("language,command,subject", [
    ("es", "buscá un video de Google", "Google"),
    ("es", "buscá un video sobre Google en YouTube", "Google"),
    ("es", "buscá Google en YouTube", "Google"),
    ("es", "buscá un video de jazz de Google en YouTube", "jazz de Google"),
    ("en", "find a video about Google on YouTube", "Google"),
    ("en", "search for Google on YouTube", "Google"),
])
def test_site_like_name_in_the_query_stays_in_the_subject(language: str, command: str, subject: str) -> None:
    step, = router().parse(command, language, final=True)

    assert (step.status, step.line) == (READY, youtube_search(subject))


def test_named_site_at_the_end_keeps_an_earlier_site_name_in_the_query() -> None:
    step, = router().parse("buscá un video de jazz en Google en YouTube", "es", final=True)

    assert (step.status, step.line) == (READY, youtube_search("jazz en Google"))


@pytest.mark.parametrize("language,command,subject", [
    ("es", "buscá un video sobre cómo remar en kayak de mar", "cómo remar en kayak de mar"),
    ("en", "find a video about how to pack for kayak camping", "how to pack for kayak camping"),
])
def test_site_like_words_inside_the_video_subject_do_not_hijack_it(
        language: str, command: str, subject: str) -> None:
    step, = router().parse(command, language, final=True)

    assert (step.status, step.line) == (READY, youtube_search(subject))


@pytest.mark.parametrize("language,command,subject", [
    ("es", 'buscá un video sobre "cómo remar en kayak de mar"', "cómo remar en kayak de mar"),
    ("en", 'find a video about "how to pack for kayak camping"', "how to pack for kayak camping"),
])
def test_quoted_video_subject_keeps_its_site_like_words(
        language: str, command: str, subject: str) -> None:
    step, = router().parse(command, language, final=True)

    assert (step.status, step.line) == (READY, youtube_search(subject))


@pytest.mark.parametrize("language,command,query", [
    ("es", "buscá un video sobre cómo remar en kayak de mar en Google", "cómo remar en kayak de mar"),
    ("en", "find a video about how to pack for kayak camping on Google", "how to pack for kayak camping"),
])
def test_trailing_site_still_wins_when_the_subject_names_a_site_like_word(
        language: str, command: str, query: str) -> None:
    step, = router().parse(command, language, final=True)

    assert (step.status, step.line) == (READY, google_search(query))


@pytest.mark.parametrize("language,command,query", [
    ("es", "buscá en Google un video sobre cómo remar en kayak de mar", "cómo remar en kayak de mar"),
    ("en", "on Google find a video about how to pack for kayak camping", "how to pack for kayak camping"),
])
def test_initial_site_still_wins_when_the_subject_names_a_site_like_word(
        language: str, command: str, query: str) -> None:
    step, = router().parse(command, language, final=True)

    assert (step.status, step.line) == (READY, google_search(query))


def test_player_controls_still_resolve_on_a_video_page() -> None:
    step, = router().parse("pausá el video", "es", final=True, site="https://www.youtube.com")

    assert (step.status, step.line) == (READY, "key player.pause")
