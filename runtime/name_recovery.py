from __future__ import annotations

import difflib
import math

from .fast import Router, config
from .grounding import Encoder, words
from .snapshot import Snapshot
from .visible import available, entry

MINIMUM_LENGTH = 8
MINIMUM_PREFIX = 4
MINIMUM_SPELLING = 0.75
MINIMUM_SIMILARITY = 0.62
MINIMUM_MARGIN = 0.10
MAXIMUM_CHOICES = 12


def recover(name: str, router: Router, code: str, screen: Snapshot, encoder: Encoder) -> str | None:
    """Require spelling, semantic evidence and a unique catalog destination to agree."""
    if not name.isalpha() or not MINIMUM_LENGTH <= len(name) <= 48:
        return None

    installed = router._apps_index()
    sites = config()["sites"]
    controls = {words(item.label) for item in screen.elements if available(item) and entry(item)}
    candidates = installed.keys() | sites.keys() | controls
    nearby = difflib.get_close_matches(name, candidates, n=MAXIMUM_CHOICES, cutoff=MINIMUM_SPELLING)
    if not nearby or not nearby[0].startswith(name[:MINIMUM_PREFIX]):
        return None

    try:
        scores = encoder.similarities(name, nearby)
    except (RuntimeError, ValueError, OSError):
        return None
    if len(scores) != len(nearby) or not all(map(math.isfinite, scores)):
        return None

    best = max(scores)
    if best < MINIMUM_SIMILARITY or scores[0] != best:
        return None
    names = [key for key, score in zip(nearby, scores, strict=True) if best - score < MINIMUM_MARGIN]
    if any(key in controls or key in installed and key in sites for key in names):
        return None

    lines = {router.resolve(key, code) for key in names}
    return lines.pop() if len(lines) == 1 else None
