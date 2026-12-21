from __future__ import annotations

from typing import Protocol


class AppCatalog(Protocol):
    def index(self) -> dict[str, str]:
        """Return folded app names mapped to bundle paths."""
        ...

    def default_browser(self) -> str | None:
        """Return the default browser bundle path, or None when unknown."""
        ...

    def default_for_path(self, path: str) -> str | None:
        """Return the app the system opens this path with, or None when unknown."""
        ...

    def is_browser(self, app_path: str) -> bool:
        """Return whether the app at app_path is a known browser."""
        ...


_catalog: AppCatalog | None = None


def use(catalog: AppCatalog | None) -> AppCatalog | None:
    """Select the app catalogue, returning the previously selected one.

    Args:
        catalog: Catalogue to use, or None to restore the system lookup.

    Returns:
        The catalogue selected before this call.
    """
    global _catalog
    previous = _catalog
    _catalog = catalog
    return previous


def current() -> AppCatalog | None:
    """Return the selected app catalogue, or None for the system lookup."""
    return _catalog
