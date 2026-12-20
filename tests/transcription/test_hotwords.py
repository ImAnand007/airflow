from __future__ import annotations

from collections.abc import Iterator

import pytest

from runtime import lang as L
from runtime.host import appcatalog
from transcription.bias import hot_words_for, words_for

INSTALLED_APPS = ["safari", "notes", "calendar"]



class CountingAppCatalog:
    def __init__(self, app_names: list[str]) -> None:
        self.app_names = list(app_names)
        self.index_calls = 0

    def index(self) -> dict[str, str]:
        """Return the deterministic inventory and count every enumeration."""
        self.index_calls += 1
        return {name: f"/Applications/{name}.app" for name in self.app_names}

    def default_browser(self) -> str | None:
        return None

    def is_browser(self, app_path: str) -> bool:
        return False


@pytest.fixture
def counting_apps() -> Iterator[CountingAppCatalog]:
    catalog = CountingAppCatalog(INSTALLED_APPS)
    previous = appcatalog.use(catalog)
    try:
        yield catalog
    finally:
        appcatalog.use(previous)


def test_one_app_inventory_serves_every_language(counting_apps: CountingAppCatalog) -> None:
    expected = {word for code in L.available() for word in words_for(code, apps=INSTALLED_APPS)}

    assert hot_words_for("auto", None) == sorted(expected)
    assert counting_apps.index_calls == 1
