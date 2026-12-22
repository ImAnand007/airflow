from __future__ import annotations

from ..effects import Effect
from ..host.events import MODS
from ..layout import KEYCODES
from .schema import Delivery

REFUSAL_DETAIL = "the system handles this shortcut; it is never posted to a process"


def normalize(combo: str) -> frozenset[str | int]:
    """The keys a combo holds down, the same for every order and every name of a key."""
    parts = (combo or "").lower().replace(" ", "").split("+")

    return frozenset(MODS.get(part) or KEYCODES.get(part, part) for part in parts if part)


def configured() -> frozenset[frozenset[str | int]]:
    """The shortcuts the system owns, from data/fast.yaml: background.system_shortcuts."""
    from ..fast import config
    listed = (config().get("background") or {}).get("system_shortcuts") or ()
    return frozenset(normalize(combo) for combo in listed)


def is_system_shortcut(combo: str) -> bool:
    """Whether the system acts on this shortcut, so a process must never receive it."""
    return normalize(combo) in configured()


def check(combo: str) -> Delivery | None:
    """The refusal for a shortcut the system owns, or None when an app may receive it."""
    if not combo or not is_system_shortcut(combo):
        return None

    return Delivery(via="refused", ok=False, detail=REFUSAL_DETAIL, effect=Effect.REJECTED)
