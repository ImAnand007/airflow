from __future__ import annotations

from ..effects import Effect
from .schema import Delivery

REFUSAL_DETAIL = "the system handles this shortcut; it is never posted to a process"


def normalize(combo: str) -> str:
    """A combo as an order-independent set of keys, so "cmd+shift+3" is "3+cmd+shift"."""
    parts = (part.strip().lower() for part in (combo or "").replace(" ", "").split("+"))
    return "+".join(sorted(part for part in parts if part))


def configured() -> frozenset[str]:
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
