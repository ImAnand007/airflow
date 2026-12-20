from difflib import get_close_matches

import pytest

from runtime.fast import Router
from tests.routing.test_routing import Commands


def catalog() -> Router:
    """Include installed names which compete with sites or visible controls."""
    apps = {name.lower(): f"/{name}.app" for name in ("Mail", "Shortcuts", "Pages", "Paint", "Pints")}

    def resolve(name: str, cutoff: float, prefix: bool) -> tuple[str, str] | None:
        matches = get_close_matches(name, apps, n=1, cutoff=cutoff)
        return (apps[matches[0]], "fuzzy") if matches else None

    router = Router(apps_index=lambda: apps, apps_resolve=resolve)
    router.browser_path = lambda: None
    return router


@pytest.mark.parametrize(("text", "expected"), [
    ("abrí gemail", 'open_url "https://mail.google.com"'),
    ("abrí google mail", 'open_url "https://mail.google.com"'),
    ("abrí excalidraw", 'open_url "https://excalidraw.com"'),
    ("abrí Mail", 'open_app "Mail"'),
    ("abrí shorts", None),
    ("vamos a shorts", None),
    ("abrí paints", None),
])
def test_catalog_compares_sites_and_apps_together(text: str, expected: str | None) -> None:
    step, = catalog().parse(text, "es", final=True)
    assert step.line == expected
