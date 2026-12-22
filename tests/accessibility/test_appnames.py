from collections.abc import Iterator

import pytest

from runtime import apps
from runtime.host import appcatalog


class _Installed:
    def __init__(self) -> None:
        self.names: list[str] = []

    def index(self) -> dict[str, str]:
        """Return a bundle path for each configured name."""
        return {name: f"/Fixture/{name}.app" for name in self.names}

    def default_browser(self) -> str | None:
        """Return no default browser."""
        return None

    def default_for_path(self, path: str) -> str | None:
        """Return no app for any path."""
        return None

    def is_browser(self, app_path: str) -> bool:
        """Return whether an app is a browser, which none is."""
        return False


@pytest.fixture
def installed() -> Iterator[_Installed]:
    catalog = _Installed()
    previous = appcatalog.use(catalog)
    try:
        yield catalog
    finally:
        appcatalog.use(previous)


@pytest.mark.parametrize(("names", "said", "expected"), [
    (["chromium", "google chrome"], "Chrome", "google chrome"),
    (["chromium", "google chrome canary", "google chrome"], "Chrome", "google chrome"),
    (["xcode", "visual studio code"], "code", "visual studio code"),
    (["world", "microsoft word"], "Word", "microsoft word"),
])
def test_an_app_that_has_the_said_word_in_its_name_wins_over_one_that_sounds_like_it(
        installed: _Installed, names: list[str], said: str, expected: str) -> None:
    installed.names = names

    assert apps.resolve(said) == (f"/Fixture/{expected}.app", "word")
    assert apps.resolve(said, cutoff=0.85, prefix=False) == (f"/Fixture/{expected}.app", "word")


def test_a_word_two_apps_share_never_opens_a_third_that_sounds_like_it(installed: _Installed) -> None:
    installed.names = ["chromium", "google chrome", "work chrome profile"]

    assert apps.resolve("Chrome") is None


@pytest.mark.parametrize(("names", "said", "expected"), [
    (["google chrome", "chrome"], "Chrome", ("chrome", "exact")),
    (["photos", "photo booth"], "photo", ("photos", "fuzzy")),
    (["books", "font book"], "book", ("books", "prefix")),
    (["spotify", "google chrome"], "espotifai", ("spotify", "fuzzy")),
    (["visual studio code", "android studio"], "visual studio", ("visual studio code", "prefix")),
    (["adobe photoshop 2025", "adobe photoshop"], "adobe photoshop", ("adobe photoshop", "exact")),
    (["adobe photoshop 2025", "adobe photoshop 2024"], "adobe photoshop", ("adobe photoshop 2025", "fuzzy")),
])
def test_the_other_ways_to_find_an_app_are_unchanged(
        installed: _Installed, names: list[str], said: str, expected: tuple[str, str]) -> None:
    name, how = expected
    installed.names = names

    assert apps.resolve(said) == (f"/Fixture/{name}.app", how)


def test_a_word_of_three_letters_names_no_app_by_a_part_of_its_name(installed: _Installed) -> None:
    installed.names = ["monitor de actividad", "one more thing"]

    assert apps.resolve("one") is None
