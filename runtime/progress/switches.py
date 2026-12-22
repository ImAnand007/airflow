from __future__ import annotations

from collections import Counter

from ..snapshot import Snapshot
from ..world.controls import describe, state
from .edits import TOGGLES


def switched(before: Snapshot, after: Snapshot) -> tuple[str, ...]:
    """The controls that turn on and off which are not as they were in the same app: `checkbox "Bold" is now on`."""
    if (before.app or {}).get("bundle_id") != (after.app or {}).get("bundle_id"):
        return ()

    was = _states(before)

    return tuple(f"{control} is now {now}" for control, now in _states(after).items() if was.get(control, now) != now)


def _states(snapshot: Snapshot) -> dict[str, str]:
    """The state of each of those controls by its name: two of one name cannot be told apart."""
    shown = [(describe(element), now) for element in snapshot.elements
             if element.kind in TOGGLES and element.label.strip() and (now := state(element))]
    times = Counter(control for control, _ in shown)

    return {control: now for control, now in shown if times[control] == 1}
