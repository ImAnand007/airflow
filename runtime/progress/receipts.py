from __future__ import annotations

from ..scope import CONTEXT_MENU
from ..snapshot import Snapshot, quote_field
from ..world import controls
from . import stagnation

MOST_NAMED_CHARACTERS = 120
GONE = "no longer shown: "
BROUGHT_UP = "brought up: "
SENTENCE_END = ". "


def receipt(change: str, before: Snapshot | None, after: Snapshot) -> str:
    """What one step did to the screen, for who only sees the last one: what it changed, took away and brought up.

    Args:
        change: What the loop concluded of the step, whose first sentence is the fact and the rest advice.
        before: The read the step ran on, or the one behind the menu or the dialog that it closed.
        after: The read that followed.
    """
    fact = change.partition(SENTENCE_END)[0].rstrip(".")
    if before is None or not _is_same_app(before, after):
        return fact

    named = (_listed(GONE, _went_away(before, after)), _listed(BROUGHT_UP, _news(before, after)))

    return "; ".join(part for part in (fact, *named) if part)


def cover(snapshot: Snapshot) -> str:
    """What is on top of the window and is read in its place: a menu, a sheet or a dialog, "" when nothing is."""
    return CONTEXT_MENU if snapshot.context_menu else snapshot.scope or snapshot.dialog


def _is_same_app(before: Snapshot, after: Snapshot) -> bool:
    return (before.app or {}).get("bundle_id") == (after.app or {}).get("bundle_id")


def _went_away(before: Snapshot, after: Snapshot) -> tuple[str, ...]:
    """What the later read no longer has, the content first. What covers it takes nothing away.

    Losing most of it is another screen, of which only the window is told.
    """
    is_only_covered = bool(cover(after)) and cover(after) != cover(before)
    if after.context_menu or is_only_covered:
        return ()

    window = (f'window "{quote_field(before.window)}"',) if before.window and before.window != after.window else ()
    gone = _news(after, before)

    return window if len(gone) >= controls.MAX_APPEARED else (*window, *reversed(gone))


def _news(before: Snapshot, after: Snapshot) -> tuple[str, ...]:
    return (*stagnation.news(before, after), *controls.appeared(before, after))


def _listed(title: str, names: tuple[str, ...]) -> str:
    listed = " ".join(", ".join(names).split())[:MOST_NAMED_CHARACTERS]

    return f"{title}{listed}" if listed else ""
