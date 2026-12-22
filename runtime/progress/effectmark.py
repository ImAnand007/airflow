from __future__ import annotations

from ..actions import Action
from ..snapshot import Snapshot
from ..world import controls
from ..world.schema import Performed

ENTRY_SEPARATOR = "   -> "
NO_EFFECT_MARK = ENTRY_SEPARATOR + "done, but nothing on screen changed"
TOLD_VERBS = frozenset(("press", "open", "menu", "drag", "key"))
MAX_NEWS_CHARACTERS = 200


def tell_effect(history: list[str], entry: int | None, action: Action | None, before: Snapshot | None,
                after: Snapshot) -> None:
    """Say on the entry of a step the state it left its control in, or what it brought up: later screens no longer do."""
    if entry is None or action is None or before is None or action.verb not in TOLD_VERBS:
        return

    app = (before.app or {}).get("bundle_id") or ""
    seen = controls.witnessed(Performed(controls.described(action, before), app, ""), before, after)
    news = " ".join(", ".join((*seen.appeared, *(text for text in after.texts if text not in before.texts))).split())
    if seen.state:
        history[entry] += f"{ENTRY_SEPARATOR}now {seen.state}"
    elif news:
        history[entry] += f"{ENTRY_SEPARATOR}brought up: {news[:MAX_NEWS_CHARACTERS]}"


def mark_no_effect(history: list[str], entry: int | None) -> int | None:
    """Mark the action's own result entry as having changed nothing, returning the marked entry."""
    if entry is None or ENTRY_SEPARATOR in history[entry]:
        return None

    history[entry] = history[entry] + NO_EFFECT_MARK
    return entry


def unmark_no_effect(history: list[str], entry: int | None) -> None:
    """Take the no-effect mark back off the entry a delayed readback has confirmed."""
    if entry is None or not history[entry].endswith(NO_EFFECT_MARK):
        return

    history[entry] = history[entry][:-len(NO_EFFECT_MARK)]
