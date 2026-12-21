from __future__ import annotations

ENTRY_SEPARATOR = "   -> "
NO_EFFECT_MARK = ENTRY_SEPARATOR + "done, but nothing on screen changed"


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
