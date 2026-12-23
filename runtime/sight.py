from __future__ import annotations

import os
from functools import cache
from typing import TYPE_CHECKING

from .axtree import ROOT, Snapshot

if TYPE_CHECKING:
    from .pictureencoding import Picture


@cache
def sight_prompt() -> str:
    """The short instructions for a turn by sight alone."""
    with open(os.path.join(ROOT, "data", "prompts", "sight.txt"), encoding="utf-8") as prompt_file:
        return prompt_file.read().strip()


def alone(snap: Snapshot, picture: Picture) -> Snapshot:
    """The read with nothing in it but what the picture shows: all a turn by sight is told of."""
    return Snapshot(app=snap.app, window=snap.window, elements=[e for e in snap.elements if e.id == picture.element_id])
