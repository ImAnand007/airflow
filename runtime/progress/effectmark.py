from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from ..actions import Action
from ..actiontiming import EFFECT_VERBS, extract_verb
from ..snapshot import Snapshot
from ..world import controls
from ..world.schema import Performed
from . import outofview, stagnation, switches
from .receipts import cover, receipt

ENTRY_SEPARATOR = "   -> "
NO_EFFECT_MARK = ENTRY_SEPARATOR + "done, but nothing on screen changed"
TOLD_VERBS = frozenset(("press", "open", "menu", "drag", "key"))
SWITCHED = f"{ENTRY_SEPARATOR}switched: "
MAX_NEWS_CHARACTERS = 200
CLOSED = "the menu closed"
CHOSEN = "chosen, and the menu closed: choosing it again does it twice"


@dataclass(frozen=True)
class Ran:
    action: Action | None = None
    before: Snapshot | None = None
    behind: Snapshot | None = None        # the last read with nothing on top: what a menu that closes shows is no news
    entry: int | None = None
    record: dict | None = None            # what the report keeps of it

    def then(self, action: Action, snapshot: Snapshot | None, entry: int | None, records: list[dict]) -> Ran:
        """The next step that ran, the last of these records, with the read it ran on and its history entry."""
        is_plain = snapshot is not None and not cover(snapshot)

        return Ran(action, snapshot, snapshot if is_plain else self.behind, entry, records[-1] if records else None)

    def keep_receipt(self, change: str, after: Snapshot) -> None:
        """Keep with the step what it did to the screen, for the check of the end, which sees only the last one."""
        if self.record is None or self.before is None:
            return

        is_uncovered = cover(self.before) and not cover(after)
        self.record["effect"] = receipt(change, self.behind if is_uncovered else self.before, after)


def tell_effect(history: list[str], entry: int | None, ran: Ran, after: Snapshot) -> None:
    """Say on the entry of a step the state it left its control in and what it brought up: later screens no longer do."""
    action, before = ran.action, ran.before
    if entry is None or action is None or before is None or action.verb not in TOLD_VERBS:
        return

    app = (before.app or {}).get("bundle_id") or ""
    if before.context_menu and not after.context_menu:
        history[entry] += f"{ENTRY_SEPARATOR}{CHOSEN if action.verb == 'press' else CLOSED}"
        before = ran.behind or before

    seen = controls.witnessed(Performed(controls.described(action, ran.before), app, ""), before, after)
    news = " ".join(", ".join((*seen.appeared, *stagnation.news(before, after))).split())
    if seen.state:
        history[entry] += f"{ENTRY_SEPARATOR}now {seen.state}"
    if news:
        history[entry] += f"{ENTRY_SEPARATOR}brought up: {news[:MAX_NEWS_CHARACTERS]}"


def has_just_chosen(history: Sequence[str]) -> bool:
    """Whether the last thing done, looks aside, was to choose an item of a menu."""
    done = next((line for line in reversed(history) if extract_verb(line) in EFFECT_VERBS), "")

    return CHOSEN in done


def tell_late(history: list[str], ran: Ran, after: Snapshot) -> None:
    """Say on the entry of the last step what a page may show later than the rest of what the step did."""
    tell_switched(history, ran, after)
    outofview.tell_gone(history, ran.entry, ran.action, ran.before, after)
    outofview.tell(history, ran.entry, ran.action, ran.before, after, ran.record)


def tell_switched(history: list[str], ran: Ran, after: Snapshot) -> None:
    """Say on the entry of a key which controls it left on or off: the same key again would switch them back.

    A page may show it later than the rest of what the key did, so every read before the next step is asked.
    """
    if ran.entry is None or ran.before is None or ran.action.verb != "key" or SWITCHED in history[ran.entry]:
        return

    switched = ", ".join(switches.switched(ran.before, after))
    if switched:
        history[ran.entry] += f"{SWITCHED}{switched[:MAX_NEWS_CHARACTERS]}"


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
