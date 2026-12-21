from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import TYPE_CHECKING

from ..actions import Action
from ..snapshot import Snapshot
from ..metrics import Event
from ..planner import BrainError, Call, ChatBrain
from ..providers.base import Brain
from .pricing import charge

if TYPE_CHECKING:
    from ..conversation import Conversation


@dataclass(frozen=True)
class Request:
    language: str
    transcript: str
    snapshot: Snapshot | None
    history: list[str]
    notes: list[str] | None
    conversation: Conversation | None = None
    picture: str | None = None
    system: str | None = None
    tier: str | None = None

    def stream(self, brain: Brain) -> Iterator[Action]:
        """Pass only the capabilities supported by this planner."""
        arguments = self.language, self.transcript, self.snapshot, self.history, self.notes
        if isinstance(brain, ChatBrain):
            return brain.plan(*arguments, conversation=self.conversation, picture=self.picture, system=self.system)
        if self.picture or self.system or self.conversation:
            raise BrainError("The selected subscription does not accept this request")
        return brain.plan(*arguments)


def event_for(call: Call, outcome: str, picture: bool) -> Event:
    """Record only model identifiers, numeric usage and a fixed status."""
    return Event(
        "model", call.provider, call.model, duration_ms=call.ms_total, first_ms=call.ms_first_token,
        first_line_ms=call.ms_first_line,
        input_tokens=call.prompt_tokens if call.usage_reported else None,
        output_tokens=call.completion_tokens if call.usage_reported else None,
        cached_tokens=call.cached_tokens if call.usage_reported else None,
        reasoning_tokens=call.reasoning_tokens, cost_usd=charge(call), images=int(picture), outcome=outcome,
    )
