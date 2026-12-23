from __future__ import annotations

from dataclasses import replace

from .fast import BRAIN, READY, Step
from .namedcontrol import action_for
from .snapshot import Snapshot

PLACE_LINES = ("open_url ", "open_path ")
PLACE_KINDS = frozenset({"link", "tab"})


def stay_on_page(steps: list[Step], code: str, front: Snapshot | None) -> list[Step]:
    """The steps with a first one that names a place of the page in front left to be pressed there.

    "Andá a imágenes" over a page with that link means the link, and not a folder or another site of that name. An
    installed app always wins, and so does a site over a link that leaves the page for somebody else's.
    """
    if not steps or front is None or not _opens_a_place(steps[0]):
        return steps

    action = action_for(steps[0].text, code, front)
    element = front.get(action.target) if action is not None and action.target is not None else None
    if element is None or not element.in_web or element.kind not in PLACE_KINDS or element.leaves:
        return steps

    return [replace(steps[0], status=BRAIN, line=None, remembered=""), *steps[1:]]


def _opens_a_place(step: Step) -> bool:
    return step.status == READY and step.intent == "open" and (step.line or "").startswith(PLACE_LINES)
