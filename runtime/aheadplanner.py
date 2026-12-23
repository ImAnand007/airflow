from __future__ import annotations

from collections.abc import Callable, Iterator
from copy import copy
from dataclasses import dataclass, field
from threading import Event
from typing import TYPE_CHECKING

from .actions import Action
from .draft import Draft
from .errors import BrainError
from .firstturn import Request, Words
from .intelligence.catalog import THINKING

MOST_WAIT_IN_SECONDS = 0.3      # for a request that is still being put together when the sentence ends

if TYPE_CHECKING:
    from .conversation import Conversation
    from .plandispatch import Planner
    from .snapshot import Snapshot


@dataclass(eq=False)
class AskedAhead:
    """A question made while the person speaks, on a copy of the planner so that its calls are told apart."""
    brain: Planner
    build: Callable[[], Request | None]
    planner: Planner = field(init=False)
    request: Request | None = None
    is_used: bool = False
    _is_settled: Event = field(default_factory=Event)

    def __post_init__(self) -> None:
        self.planner = copy(self.brain)
        if hasattr(self.planner, "tier"):
            self.planner.tier = THINKING

    @property
    def is_wasted(self) -> bool:
        """Whether it was sent and its answer was not used."""
        return self.request is not None and not self.is_used

    def lines(self) -> Iterator[Action]:
        """Build the request and ask it; nothing is asked when it cannot be built or may not be sent."""
        try:
            self.request = self.build()
        finally:
            self._is_settled.set()

        if self.request is not None:
            yield from self.request.sent_to(self.planner)

    def answers(self, wanted: Request) -> bool:
        """Whether what was asked is the very request that is wanted now."""
        self._is_settled.wait(MOST_WAIT_IN_SECONDS)

        return self.request is not None and self.request.is_the_same_as(wanted)


class AheadPlanner:
    def __init__(self, brain: Planner, draft: Draft, asked: AskedAhead) -> None:
        """A planner whose first turn is answered by what was asked ahead, when it is the very same request."""
        self.brain, self.asked = brain, asked
        self._draft: Draft | None = draft

    def plan(self, lang: str, transcript: str, snapshot: Snapshot | None, history: list[str],
             notes: list[str] | None = None, conversation: Conversation | None = None,
             picture: str | None = None, system: str | None = None) -> Iterator[Action]:
        """Give the lines asked for while the person spoke, or ask the planner now."""
        draft, self._draft = self._draft, None
        extra = {"conversation": conversation, "picture": picture, "system": system}
        given = {name: content for name, content in extra.items() if content is not None}
        ask = lambda: self.brain.plan(lang, transcript, snapshot, history, notes, **given)
        if draft is None:
            yield from ask()
            return

        wanted = Request(Words(transcript, lang), snapshot, tuple(notes or ()), picture or "", tuple(history))
        if conversation is not None or system is not None or not self.asked.answers(wanted):
            draft.abandon()
            yield from ask()
            return

        yield from self._drafted(draft, ask)

    def _drafted(self, draft: Draft, ask: Callable[[], Iterator[Action]]) -> Iterator[Action]:
        """The lines as they arrive. A question that failed before its first line is asked again."""
        try:
            for action in draft.lines():
                self.asked.is_used = True
                self._tell_the_call()
                yield action
        except BrainError:
            if self.asked.is_used:
                raise

        if self.asked.is_used:
            self._tell_the_call()
            return

        yield from ask()

    def _tell_the_call(self) -> None:
        self.brain.last = self.asked.planner.last
        if hasattr(self.brain, "earlier"):
            self.brain.earlier = self.asked.planner.earlier
