from urllib.parse import quote_plus

import pytest

from runtime.fast import BRAIN, READY, Router


def router() -> Router:
    """A router on fake apps and browser paths, with no access to this Mac."""
    rules = Router(apps_index=lambda: {}, apps_resolve=lambda *args, **kwargs: None)
    rules.browser_path = lambda: None

    return rules


def google_search(query: str) -> str:
    return f'open_url "https://www.google.com/search?q={quote_plus(query)}"'


def youtube_search(query: str) -> str:
    return f'open_url "https://www.youtube.com/results?search_query={quote_plus(query)}"'


@pytest.mark.parametrize(("language", "command", "query"), [
    ("es", "¿Podrías poner música en YouTube, por favor?", "música"),
    ("es", "¿Podrías poner Cardboard Moon Sonata en YouTube, por favor?", "Cardboard Moon Sonata"),
    ("es", "Poné Midnight Copperhead Sessions en YouTube, por favor", "Midnight Copperhead Sessions"),
])
def test_politeness_after_a_play_site_stays_out_of_the_title(
        language: str, command: str, query: str) -> None:
    step, = router().parse(command, language, final=True)

    assert (step.status, step.line, step.follow) == (READY, youtube_search(query), 1)


@pytest.mark.parametrize(("language", "command", "query"), [
    ("es", "buscá estrellas en Google, por favor", "estrellas"),
    ("es", "¿Podrías buscar Neon Rust Parade en Google, por favor?", "Neon Rust Parade"),
    ("en", "Can you look up stars on Google for me?", "stars"),
    ("en", "Hey, can you search Mothwing Orchestra on Google for me?", "Mothwing Orchestra"),
])
def test_politeness_after_a_search_site_stays_out_of_the_query(
        language: str, command: str, query: str) -> None:
    step, = router().parse(command, language, final=True)

    assert (step.status, step.line) == (READY, google_search(query))


@pytest.mark.parametrize(("language", "command", "query"), [
    ("en", "Find a video on YouTube that shows how to fix a dropped stitch in knitting",
     "how to fix a dropped stitch in knitting"),
    ("es", "Buscá un video en YouTube que muestre cómo recuperar un punto que se escapó al tejer",
     "cómo recuperar un punto que se escapó al tejer"),
    ("es", "Encontrá en YouTube un video que muestre cómo recuperar un punto que se escapó al tejer",
     "cómo recuperar un punto que se escapó al tejer"),
])
def test_a_site_between_a_video_frame_and_its_purpose_keeps_the_subject(
        language: str, command: str, query: str) -> None:
    step, = router().parse(command, language, final=True)

    assert (step.status, step.line) == (READY, youtube_search(query))


@pytest.mark.parametrize(("language", "command", "expected"), [
    ("es", 'buscá un video sobre "cómo remar en kayak de mar"',
     youtube_search("cómo remar en kayak de mar")),
    ("es", 'buscá un video sobre "cómo remar en kayak de mar" en Google, por favor',
     google_search("cómo remar en kayak de mar")),
    ("en", 'find a video about "how to pack for kayak camping" on Google for me',
     google_search("how to pack for kayak camping")),
])
def test_quoted_subjects_keep_their_site_like_words(
        language: str, command: str, expected: str) -> None:
    step, = router().parse(command, language, final=True)

    assert (step.status, step.line) == (READY, expected)


@pytest.mark.parametrize(("language", "command", "subject"), [
    ("es", "buscá un video sobre cómo remar en kayak de mar", "cómo remar en kayak de mar"),
    ("en", "find a video about how to pack for kayak camping", "how to pack for kayak camping"),
])
def test_embedded_common_nouns_do_not_become_sites(
        language: str, command: str, subject: str) -> None:
    step, = router().parse(command, language, final=True)

    assert (step.status, step.line) == (READY, youtube_search(subject))


@pytest.mark.parametrize(("language", "command"), [
    ("es", "buscá extractos bancarios en Gmail, por favor"),
    ("en", "search for bank statements on Gmail for me"),
    ("es", "buscá un video sobre cómo borrar correos en Gmail sin perderlos"),
])
def test_private_sites_still_fail_closed_with_politeness_and_video_frames(
        language: str, command: str) -> None:
    step, = router().parse(command, language, final=True)

    assert (step.status, step.line) == (BRAIN, None)
