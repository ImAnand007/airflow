from runtime.fast import BRAIN, READY, Router
from runtime.lang import fold


FAKE_APPS = {
    "notes": "/fixture/Notes.app",
    "notas": "/fixture/Notes.app",
    "calendar": "/fixture/Calendar.app",
    "calendario": "/fixture/Calendar.app",
    "calculator": "/fixture/Calculator.app",
    "calculadora": "/fixture/Calculator.app",
    "mail": "/fixture/Mail.app",
    "music": "/fixture/Music.app",
    "musica": "/fixture/Music.app",
    "messages": "/fixture/Messages.app",
    "mensajes": "/fixture/Messages.app",
    "reminders": "/fixture/Reminders.app",
    "recordatorios": "/fixture/Reminders.app",
    "safari": "/fixture/Safari.app",
}


def router(code: str) -> Router:
    """A router with a fake app table, no resolver and no default browser."""
    apps = {fold(name): path for name, path in FAKE_APPS.items()}
    rules = Router(apps_index=lambda: apps, apps_resolve=lambda *args, **kwargs: None)
    rules.browser_path = lambda: None
    rules.pack(code).folders.clear()

    return rules


def steps(text: str, code: str) -> list[tuple[str, str | None]]:
    """The status and action line of each step for a final transcript."""
    parsed = router(code).parse(text, code, final=True)

    return [(step.status, step.line) for step in parsed]


def test_spanish_open_synonyms_and_polite_requests_reach_the_fake_apps() -> None:
    assert steps("Lanzá la aplicación Recordatorios", "es") == [(READY, 'open_app "Reminders"')]
    assert steps("Iniciar la aplicación Notas", "es") == [(READY, 'open_app "Notes"')]
    assert steps("¿Podés lanzar Mensajes?", "es") == [(READY, 'open_app "Messages"')]
    assert steps("¿Serías tan amable de iniciar Recordatorios?", "es") == [(READY, 'open_app "Reminders"')]
    assert steps("Quisiera que abras la aplicación Notas", "es") == [(READY, 'open_app "Notes"')]
    assert steps("Necesito que abras Mail ahora", "es") == [(READY, 'open_app "Mail"')]
    assert steps("Me gustaría que abras el sitio de GitHub en el navegador", "es") == [
        (READY, 'open_url "https://github.com"')]


def test_english_open_prefixes_and_account_phrases_reach_the_fake_apps() -> None:
    assert steps("Could you please launch the Calendar application?", "en") == [(READY, 'open_app "Calendar"')]
    assert steps("Would you mind opening Music for me?", "en") == [(READY, 'open_app "Music"')]
    assert steps("I need you to open Safari now", "en") == [(READY, 'open_app "Safari"')]
    assert steps("Would you be so kind as to start Reminders?", "en") == [(READY, 'open_app "Reminders"')]
    assert steps("Go ahead and open the main GitHub page", "en") == [(READY, 'open_url "https://github.com"')]
    assert steps("Take me to the Netflix home page in this browser", "en") == [
        (READY, 'open_url "https://www.netflix.com"')]


def test_home_page_descriptors_and_request_qualifiers_are_stripped_from_targets() -> None:
    assert steps("Abrime la página principal de Wikipedia, por favor", "es") == [
        (READY, 'open_url "https://www.wikipedia.org"')]
    assert steps("Llevame a la portada de GitHub", "es") == [(READY, 'open_url "https://github.com"')]
    assert steps("abrí Safari para mí", "es") == [(READY, 'open_app "Safari"')]
    assert steps("Open Spotify's homepage for me", "en") == [(READY, 'open_url "https://open.spotify.com"')]
    assert steps("Please open the Calculator application now", "en") == [(READY, 'open_app "Calculator"')]
    assert steps("Would you open the GitHub website for me?", "en") == [(READY, 'open_url "https://github.com"')]


def test_want_open_phrases_resolve_known_targets_in_both_languages() -> None:
    assert steps("Quiero la página de inicio de Wikipedia abierta en la computadora", "es") == [
        (READY, 'open_url "https://www.wikipedia.org"')]
    assert steps("I want the Wikipedia home page open on the computer", "en") == [
        (READY, 'open_url "https://www.wikipedia.org"')]
    assert steps("open example.com in the browser", "en") == [(READY, 'open_url "https://example.com"')]


def test_want_open_phrases_without_a_known_target_keep_the_no_verb_intent() -> None:
    for code, text in (("es", "Quiero la puerta abierta"), ("en", "I want the door open")):
        parsed = router(code).parse(text, code, final=True)

        assert [(step.intent, step.status, step.line) for step in parsed] == [("none", BRAIN, None)]


def test_unknown_and_motion_requests_do_not_become_open_actions() -> None:
    for code, text in (("es", "quiero ir a la playa"), ("es", "abrí el libro"), ("en", "I want a coffee"),
                       ("en", "open example.com in a new tab"), ("en", "no open Wikipedia")):
        parsed = router(code).parse(text, code, final=True)

        assert [(step.status, step.line) for step in parsed] == [(BRAIN, None)], text


def test_quick_app_and_website_cases_resolve_without_early_conflicts() -> None:
    from benchmark.challenges.quick import measure, requests

    selected = [task for task in requests() if task.family in ("openapp", "website")]
    results = measure(selected)

    assert results
    assert [result.id for result in results if not result.ok or result.early_conflict] == []
