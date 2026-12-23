from __future__ import annotations

from ..actions import Action
from ..snapshot import Element, Snapshot
from . import stagnation

OUT_OF_VIEW = "   -> brought up elsewhere on this page, out of view: "
GONE = "   -> it is not on the page any more"
MOST_CHARACTERS = 200
CAN_BRING_UP = frozenset(("press", "open", "key", "type"))


def tell(history: list[str], entry: int | None, action: Action | None, before: Snapshot | None, after: Snapshot,
         record: dict | None = None) -> None:
    """Say on the entry of a step what it wrote in a part of the page that is scrolled out of view.

    A form tells below itself that it was sent, and who sees nothing new sends it again. A page may write it later
    than the rest, so every read before the next step is asked.
    """
    if entry is None or action is None or before is None or action.verb not in CAN_BRING_UP:
        return
    if OUT_OF_VIEW in history[entry] or not _is_same_page(before, after):
        return

    news = " ".join(" | ".join(_news(before, after)).split())[:MOST_CHARACTERS]
    if not news:
        return

    history[entry] += f"{OUT_OF_VIEW}{news}"
    if record is not None:
        record["effect"] = "; ".join(part for part in (str(record.get("effect") or ""), f"brought up: {news}") if part)


def tell_gone(history: list[str], entry: int | None, action: Action | None, before: Snapshot | None,
              after: Snapshot) -> None:
    """Say on the entry of a press that its control went away with it: pressed again, its number is another one."""
    if entry is None or action is None or before is None or action.verb != "press" or GONE in history[entry]:
        return

    pressed = before.get(action.target) if action.target is not None and action.start is None else None
    if pressed is None or not pressed.in_web or not pressed.label or not _is_same_page(before, after):
        return
    if after.context_menu or after.dialog or after.scope:
        return

    if not any(_name(element) == _name(pressed) for element in after.elements):
        history[entry] += GONE


def _name(element: Element) -> tuple[str, str]:
    return element.kind, element.label


def _news(before: Snapshot, after: Snapshot) -> list[str]:
    """The texts out of view that were nowhere on the page before the step."""
    known = {*before.texts_out_of_view, *before.texts, *before.whole_texts, *after.texts}

    return stagnation.unknown_texts(after.texts_out_of_view, known)


def _is_same_page(before: Snapshot, after: Snapshot) -> bool:
    earlier, later = before.binding, after.binding
    if earlier is None or later is None or earlier.page is None:
        return False

    return (earlier.window, earlier.page, earlier.url) == (later.window, later.page, later.url)
