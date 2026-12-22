from __future__ import annotations

from .identity import Identities
from .screen import Screen


def screen_fingerprint(screen: Screen, counter: int | None, identities: Identities) -> int:
    """Identify the visible state, using the counter while a counter goal is tracked."""
    if counter is not None:
        return hash((screen.window, identities.handle(screen.window_handle), counter))

    return hash((screen.tree, identities.picture(screen.pixels), screen.appearance, screen.menus, screen.numbers,
                 identities.handle(screen.window_handle), screen.document_title))
