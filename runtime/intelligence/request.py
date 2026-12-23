from __future__ import annotations

import inspect
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from ..actions import Action
from ..snapshot import Snapshot
from ..metrics import Event
from ..planner import BrainError, Call
from ..providers.base import Brain
from .pricing import charge, is_cost_unknown

if TYPE_CHECKING:
    from ..conversation import Conversation
    from ..revision import Ticket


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
        return brain.plan(*arguments, **self._optional_arguments(brain))

    def _optional_arguments(self, brain: Brain) -> dict[str, object]:
        """The extra capabilities this planner accepts, refusing a request it cannot take."""
        parameters = inspect.signature(brain.plan).parameters
        takes_any = any(parameter.kind is inspect.Parameter.VAR_KEYWORD for parameter in parameters.values())
        optional: dict[str, object] = {}
        for name in ("conversation", "picture", "system"):
            value = getattr(self, name)
            if value is None:
                continue
            if takes_any or name in parameters:
                optional[name] = value
                continue
            raise BrainError("The selected subscription does not accept this request")
        return optional


@dataclass
class Turn:
    ticket: Ticket | None
    charged: list[Call] = field(default_factory=list)       # what was sent for it before the call that answers it

    def ended(self, call: Call) -> None:
        """Keep a call that may have been charged for, whether or not its reply was of use."""
        if charge(call) is not None or is_cost_unknown(call):
            self.charged.append(call)


def takes_picture(brain: Brain) -> bool:
    """Whether this planner can be handed a picture of the screen (runtime/look.py)."""
    if not hasattr(brain, "plan"):
        return False
    try:
        return "picture" in inspect.signature(brain.plan).parameters
    except (TypeError, ValueError):
        return False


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
