from __future__ import annotations

from collections.abc import Callable, Iterator
from copy import copy
from dataclasses import dataclass
from typing import TYPE_CHECKING

from .. import model_options
from ..actions import Action
from ..errors import Interrupted
from ..snapshot import Snapshot
from ..planner import BrainError, Call, ChatBrain
from ..providers.base import Brain
from ..revision import Revision, Ticket
from .budget import Allowance
from .catalog import FAST, THINKING
from .feedback import ResearchResult, research_outcome, verified_outcome
from .policy import ROUTING_MODELS, Policy
from .request import Request, event_for
from .routing import Routing, is_lengthened

if TYPE_CHECKING:
    from ..conversation import Conversation
    from ..me import Vault
    from ..progress.tracker import Progress
    from ..measurement import Measurement


@dataclass(frozen=True)
class Controls:
    policy: Policy
    allowance: Allowance
    measurement: Measurement
    current: Callable[[], bool]
    backup: Callable[[], Brain] | None = None
    revision: Revision | None = None


class Dispatch:
    cloud = True
    tier: str | None = None      # the session sets it for a task; a command leaves it unset

    def __init__(self, primary: Brain, controls: Controls):
        self.primary = primary
        self.controls = controls
        self.sees_content = primary.sees_content
        self.last = Call()
        self.vault: Vault | None = None

    def warm(self) -> None:
        """Never contact a retired account or start the fallback speculatively."""
        if self.controls.current() and isinstance(self.primary, ChatBrain):
            self.primary.warm()

    def plan(self, lang: str, transcript: str, snap: Snapshot | None, history: list[str],
             notes: list[str] | None = None) -> Iterator[Action]:
        """Expose text-only capabilities for subscription programs."""
        yield from self._run(Request(lang, transcript, snap, history, notes))

    def _run(self, request: Request) -> Iterator[Action]:
        revision = self.controls.revision
        ticket = revision.ticket() if revision else None
        yielded = False
        try:
            for action in self._attempt(self.primary, request, ticket):
                yielded = True
                yield action
            return
        except BrainError as error:
            unsupported_inputs = request.picture is not None or request.system is not None
            if (yielded or error.status_code not in (402, 429) or not self.controls.backup
                    or request.conversation or unsupported_inputs):
                raise

        if not self.controls.current() or (ticket and not revision.is_current(ticket)):
            raise BrainError("The request changed")
        backup = self.controls.backup()
        if not self.sees_content and backup.sees_content:
            raise BrainError("The backup would receive additional window content")
        yield from self._attempt(backup, request, ticket)

    def _route(self, brain: ChatBrain, request: Request) -> None:
        routing = Routing(self.controls.policy, self.controls.allowance.path, brain.model)
        route = routing.choose(request, brain.escalated, self._tier(request))
        brain.route = route.category or route.tier
        if route.category or route.model != brain.model:
            brain.selected_model = route.model
        brain.limited_reasoning = route.reasoning

        if request.conversation:
            request.conversation.select_model(brain.selected_model or brain.escalated or brain.model)

    def _tier(self, request: Request) -> str:
        """A task thinks; a command is fast until its own planner calls the request long."""
        if self.tier == THINKING or is_lengthened(request.history):
            return THINKING

        return FAST

    def _attempt(self, provider: Brain, request: Request, ticket: Ticket | None) -> Iterator[Action]:
        self._check_current(ticket)
        # Drafts can overlap. Each stream owns its own Call and vault reference.
        brain = copy(provider)
        brain.vault = self.vault
        has_guard = hasattr(brain, "guard")
        if isinstance(brain, ChatBrain):
            brain.log_usage = False
            if provider is self.primary and brain.provider == "openrouter":
                self._route(brain, request)
            if request.picture:
                brain.selected_model = model_options.picture_model(brain.provider, brain.selected_model, brain.model)
        if has_guard:
            brain.guard = lambda: self._check_current(ticket)
        stream = request.stream(brain)
        month = self.controls.allowance.reserve(self.controls.policy) if has_guard else None
        try:
            self._check_current(ticket)
        except BrainError:
            self.controls.allowance.settle(month, 0.0)
            raise
        self.controls.measurement.sent()
        pending: list[Action] = []
        outcome = "interrupted"
        try:
            for action in stream:
                self.last = brain.last
                if month or action.verb == "done" or pending:
                    pending.append(action)
                else:
                    self._check_current(ticket)
                    yield action
            outcome = "error" if brain.last.cut or brain.last.errors else "ok"
        except Interrupted:
            outcome = "interrupted"
            raise
        except BrainError as error:
            outcome = {401: "auth", 403: "auth", 402: "quota", 429: "quota"}.get(error.status_code, "error")
            raise
        finally:
            close = getattr(stream, "close", None)
            if close:
                close()
            self.last = brain.last
            event = event_for(brain.last, outcome, request.picture is not None)
            self.controls.measurement.model(event)
            cost = 0.0 if outcome in ("auth", "quota") and event.cost_usd is None else event.cost_usd
            self.controls.allowance.settle(month, cost)

        # A terminal line and budget-limited requests wait for the final usage chunk.
        for action in pending:
            self._check_current(ticket)
            yield action
            if action.verb == "done":
                return

    def _check_current(self, ticket: Ticket | None = None) -> None:
        if not self.controls.current():
            raise Interrupted("The active account changed")
        revision = self.controls.revision
        if ticket is not None and revision is not None and not revision.is_current(ticket):
            raise Interrupted("The request changed")


class VisualDispatch(Dispatch):
    primary: ChatBrain

    @property
    def provider(self) -> str:
        """Enable the existing escalation rule only for automatic model choices."""
        policy = self.controls.policy
        if policy.model or policy.profile != "balanced" or not policy.allow_recovery:
            return ""
        return self.primary.provider

    @property
    def model(self) -> str:
        """Report the configured model to the task budget."""
        return self.primary.model

    @property
    def recovery_base(self) -> str:
        """Treat both automatic Flash provider orderings as the same planner."""
        if self.controls.policy.primary == "key" and self.model in ROUTING_MODELS[:2]:
            return ROUTING_MODELS[0]

        return self.model

    def record_outcome(self, progress: Progress) -> None:
        """Exclude cancelled requests and unverified planner claims from learning."""
        if not self.controls.policy.adaptive or not self.controls.current():
            return

        outcome = verified_outcome(progress)
        if outcome:
            self.controls.measurement.route(self.controls.allowance.path, outcome)

    def record_research_outcome(self, result: ResearchResult) -> None:
        """Exclude unproved, private or unexecuted research from learning."""
        if not self.controls.policy.adaptive or not self.controls.current():
            return

        outcome = research_outcome(result)
        if outcome:
            self.controls.measurement.route(self.controls.allowance.path, outcome)

    def escalate(self, model: str) -> None:
        """Delegate the one permitted in-account model upgrade."""
        self.primary.escalate(model)

    def restore(self) -> None:
        """Restore the primary when the task ends."""
        self.primary.restore()

    def plan(self, lang: str, transcript: str, snap: Snapshot | None, history: list[str],
             notes: list[str] | None = None, conversation: Conversation | None = None,
             picture: str | None = None, system: str | None = None) -> Iterator[Action]:
        """Advertise image and conversation support only when the primary accepts them."""
        yield from self._run(Request(lang, transcript, snap, history, notes, conversation, picture, system))
