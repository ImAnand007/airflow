from __future__ import annotations

from . import livename
from .pointrules import Evidence, Judged

CHANGED = "what is at the point changed before dispatch"


def change_reason(previous: Judged, current: Judged) -> str | None:
    """Explain a mismatch between the approved point and the final read, where a figure that moved on is none."""
    if current.failure:
        return current.failure

    risk, risk_now = (judged.risk and (judged.risk.kind, judged.risk.ask) for judged in (previous, current))
    if risk != risk_now or len(previous.found) != len(current.found):
        return CHANGED

    return None if all(map(_is_same, previous.found, current.found)) else CHANGED


def _is_same(before: Evidence, now: Evidence) -> bool:
    names = (before.words, now.words), (before.live_name, now.live_name), (before.anchor, now.anchor)
    is_same_point = (before.point, before.readable) == (now.point, now.readable)

    return is_same_point and all(livename.is_same_name(*pair) for pair in names)
