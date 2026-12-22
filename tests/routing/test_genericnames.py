import pytest

from runtime.fast import BRAIN, READY, WAIT, Router

APPS = {
    "app store": "/Fixture/App Store.app",
    "notes": "/Fixture/Notes.app",
    "notas": "/Fixture/Notes.app",
    "website builder": "/Fixture/Website Builder.app",
}


def _lines(request: str, language: str, installed: dict[str, str], is_final: bool = True) -> list[tuple[str, str | None]]:
    router = Router(apps_index=lambda: installed, apps_resolve=lambda *names, **options: None,
                    is_folder=lambda path: False)
    router.browser_path = lambda: None

    return [(step.status, step.line) for step in router.parse(request, language, final=is_final)]


@pytest.mark.parametrize(("request_text", "language", "line"), [
    ("open the app store", "en", 'open_app "App Store"'),
    ("go to the App Store please", "en", 'open_app "App Store"'),
    ("open the app store app", "en", 'open_app "App Store"'),
    ("open the website builder", "en", 'open_app "Website Builder"'),
    ("abrí la app store", "es", 'open_app "App Store"'),
    ("abrime la aplicación App Store", "es", 'open_app "App Store"'),
])
def test_a_generic_word_that_is_part_of_an_installed_name_is_kept(
        request_text: str, language: str, line: str) -> None:
    assert _lines(request_text, language, APPS) == [(READY, line)]


@pytest.mark.parametrize(("request_text", "language", "line"), [
    ("open the notes app", "en", 'open_app "Notes"'),
    ("open the app notes", "en", 'open_app "Notes"'),
    ("open the YouTube website", "en", 'open_url "https://www.youtube.com"'),
    ("abrí la app de notas", "es", 'open_app "Notes"'),
])
def test_a_generic_word_beside_a_name_is_still_left_out(request_text: str, language: str, line: str) -> None:
    installed = {**APPS, "app": "/Fixture/App.app"}

    assert _lines(request_text, language, installed) == [(READY, line)]


def test_a_longer_target_that_starts_with_an_installed_name_is_not_that_app() -> None:
    assert _lines("open the app store page about cats", "en", APPS) == [(BRAIN, None)]


def test_a_name_that_starts_with_a_generic_word_opens_once_it_is_whole() -> None:
    assert _lines("open the app", "en", APPS, is_final=False) == [(WAIT, None)]
    assert _lines("open the app store", "en", APPS, is_final=False) == [(READY, 'open_app "App Store"')]
