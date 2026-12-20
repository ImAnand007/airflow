from __future__ import annotations

import math
import time
from collections import deque
from collections.abc import Callable

from .grounding import Encoder, words
from .turncontext import MAXIMUM_AGE, Focus

MAXIMUM_TOPICS = 6
MINIMUM_RELEVANCE = 0.55
MINIMUM_MARGIN = 0.10


class TopicHistory:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._topics: deque[Focus] = deque(maxlen=MAXIMUM_TOPICS)

    def clear(self) -> None:
        """Forget every subject in this session."""
        self._topics.clear()

    def _recent(self) -> list[Focus]:
        now = self._clock()
        valid = [item for item in self._topics if 0 <= now - item.at < MAXIMUM_AGE]
        self._topics.clear()
        self._topics.extend(valid)
        return valid

    def remember(self, focus: Focus) -> None:
        """Promote a subject without refreshing the timestamp of a reused reference."""
        if not focus.topic:
            return
        recent = self._recent()
        self._topics.clear()
        self._topics.extend(item for item in recent if words(item.topic) != words(focus.topic))
        self._topics.append(Focus(focus.at, topic=focus.topic))

    def select(self, description: str, encoder: Encoder) -> Focus | None:
        """Require a unique lexical or semantic match for qualified references."""
        recent = self._recent()
        if not recent or not description:
            return recent[-1] if recent else None
        phrase = words(description)
        if not phrase:
            return None
        exact = [item for item in recent if f" {phrase} " in f" {words(item.topic)} "]
        if exact:
            return exact[0] if len(exact) == 1 else None

        try:
            scores = encoder.similarities(description, [item.topic for item in recent])
        except (RuntimeError, ValueError, OSError):
            return None
        if len(scores) != len(recent) or not all(map(math.isfinite, scores)):
            return None
        best = max(scores)
        if best < MINIMUM_RELEVANCE or sum(best - score < MINIMUM_MARGIN for score in scores) != 1:
            return None
        return recent[scores.index(best)]
