from __future__ import annotations

from collections.abc import Mapping, Sequence

from .pack import _Pack
from .phrases import PhraseIndex
from .site_catalog import config


def width_after_courtesy(pack: _Pack, tokens: Sequence[str], verbs: PhraseIndex) -> int:
    """How many of these words are one of the verbs with the courtesy before it, or zero."""
    start = 0
    while True:
        if width := verbs.width_at(tokens, start):
            return start + width
        courtesy = pack.open_prefixes.width_at(tokens, start) or pack.fillers.width_at(tokens, start)
        if not courtesy:
            return 0
        start += courtesy


def is_a_known_place(pack: _Pack, name: Sequence[str], installed: Mapping[str, str]) -> bool:
    """Whether these words are, letter by letter, the name of an installed app or of a known site.

    What only sounds like one is never switched to: "pasá a la siguiente" is no app, and "poné música" plays some.
    """
    if not name or tuple(name) in pack.play_generic:
        return False
    said = " ".join(name)

    return said in installed or said in config()["sites"] or said in pack.aliases


def app_to_quit(pack: _Pack, name: Sequence[str], installed: Mapping[str, str]) -> str | None:
    """The path of the app named to be closed; none for a browser, whose windows hold more than what was said."""
    path = installed.get(" ".join(name)) if name else None
    if path is None:
        return None
    is_browser = path.rsplit("/", 1)[-1].removesuffix(".app").lower() in config()["browser_apps"]

    return None if is_browser else path
