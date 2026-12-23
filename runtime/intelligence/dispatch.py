from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from copy import copy
from dataclasses import dataclass, replace
from functools import partial
from typing import TYPE_CHECKING

from .. import afterthought, local_endpoint, model_options, watchadvice
from ..actions import Action
from ..errors import Interrupted, Unreadable
from ..snapshot import Snapshot
from ..planner import BrainError, Call, ChatBrain
from ..providers.base import Brain, RoutedBrain
from ..revision import Revision, Ticket
from . import sentinel
from .budget import Allowance
from .catalog import FAST, THINKING
from .feedback import verified_outcome
from .interruptible import InterruptibleReply, left_call
from .policy import Policy, account_for
from .pricing import settled
from .request import Request, Turn, event_for
from .routing import Routing, is_lengthened

if TYPE_CHECKING:
    from ..conversation import Conversation
    from ..me import Vault
    from ..progress.tracker import Progress
    from ..measurement import Measurement

RESEND_PAUSES_IN_SECONDS = (0.0, 1.0, 2.0, 4.0, 8.0)     # a network seen to drop for 28 s must not end a task
PAUSE_STEP_IN_SECONDS = 0.1
MOST_UNREADABLE_RESENDS = 1     # each of these replies may have been charged, unlike a network that dropped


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
        self.primary, self.controls = primary, controls
        self.sees_content = primary.sees_content
        self.last = Call()
        self.earlier: tuple[Call, ...] = ()      # what the same turn was charged for before the last call
        self.vault: Vault | None = None
        self.origin: Snapshot | None = None
        self.resend_pauses = RESEND_PAUSES_IN_SECONDS
        self._watch_guard = sentinel.Guard()

    def warm(self) -> None:
        """Never contact a retired account or start the fallback speculatively."""
        if self.controls.current() and hasattr(self.primary, "warm"):
            self.primary.warm()

    def plan(self, lang: str, transcript: str, snap: Snapshot | None, history: list[str],
             notes: list[str] | None = None, tier: str | None = None) -> Iterator[Action]:
        """Expose text-only capabilities for subscription programs."""
        request = Request(lang, transcript, snap, history, notes, tier=self._request_tier(tier))
        return self._run(request)

    def _run(self, request: Request) -> Iterator[Action]:
        revision = self.controls.revision
        turn = Turn(revision.ticket() if revision else None)
        yielded = needs_backup = False
        pauses, unreadable = iter(self.resend_pauses), 0
        while not needs_backup:
            try:
                for action in self._watch_guard.plan(request, partial(self._attempt, self.primary, turn=turn),
                                                     has_a_choice=not self.controls.policy.model):
                    yielded = True
                    yield action
                return
            except BrainError as error:
                needs_backup = error.status_code in (402, 429) and self.controls.backup is not None
                unreadable += isinstance(error, Unreadable)
                can_resend = error.is_passing and unreadable <= MOST_UNREADABLE_RESENDS and not needs_backup
                pause = next(pauses, None) if can_resend else None
                if yielded or pause is None and not needs_backup:
                    raise

            self._pause(pause or 0.0)
            if not self.controls.current() or (turn.ticket and not revision.is_current(turn.ticket)):
                raise BrainError("The request changed")
            request = replace(request, conversation=self._fresh_conversation(request))

        backup = self.controls.backup()
        if not self.sees_content and backup.sees_content:
            raise BrainError("The backup would receive additional window content")
        yield from self._attempt(backup, self._for_backup(request, backup), turn)

    def _pause(self, seconds: float) -> None:
        """Wait before a request is sent again, for as long as the person still wants it."""
        until = time.monotonic() + seconds
        while self.controls.current() and (left := until - time.monotonic()) > 0:
            time.sleep(min(PAUSE_STEP_IN_SECONDS, left))

    def _for_backup(self, request: Request, backup: Brain) -> Request:
        """Give the backup the inputs it accepts: a fresh exchange and only the picture it can read."""
        if not isinstance(backup, ChatBrain):
            return replace(request, conversation=None, picture=None, system=None)
        picture = request.picture if self._reads_pictures(request, backup) else None
        return replace(request, conversation=self._fresh_conversation(request), picture=picture)

    @staticmethod
    def _reads_pictures(request: Request, backup: ChatBrain) -> bool:
        return request.picture is not None and model_options.supports_picture(backup.provider, backup.model)

    @staticmethod
    def _fresh_conversation(request: Request) -> Conversation | None:
        if request.conversation is not None:
            request.conversation.reset()
        return request.conversation

    def _prepare(self, brain: Brain, request: Request, is_primary: bool) -> None:
        """Choose the model of this turn and how much it thinks. A subscription always keeps its own model."""
        if not isinstance(brain, RoutedBrain):
            brain.limited_reasoning = is_primary and _has_something_to_work_out(request)
            return
        if is_primary:
            self._route(brain, request)
        if request.picture:
            brain.selected_model = model_options.picture_model(brain.provider, brain.selected_model, brain.model)

    def _route(self, brain: RoutedBrain, request: Request) -> None:
        account = account_for(brain.provider)
        routing = Routing(self.controls.policy, self.controls.allowance.path, brain.model, account,
                          brain.provider)
        route = routing.choose(request, brain.escalated, self._tier(request))
        brain.route = route.category or route.tier
        if self.controls.policy.model or route.category or route.model != brain.model:
            brain.selected_model = route.model
        is_guard = not self.controls.policy.model and watchadvice.is_quiet(request.notes)
        brain.limited_reasoning = not is_guard and _has_something_to_work_out(request, route.reasoning)

        if request.conversation:
            request.conversation.select_model(brain.selected_model or brain.escalated or brain.model)

    def _tier(self, request: Request) -> str:
        """A task runs on the task tier; a command is fast until its own planner calls the request long."""
        tier = request.tier if request.tier is not None else self.tier
        if tier == THINKING or is_lengthened(request.history):
            return THINKING

        return FAST

    def _request_tier(self, tier: str | None) -> str | None:
        """The tier travels with the request; the shared attribute is only the default."""
        return self.tier if tier is None else tier

    def _attempt(self, provider: Brain, request: Request, turn: Turn) -> Iterator[Action]:
        ticket = turn.ticket
        self._check_current(ticket)
        # Drafts can overlap. Each stream owns its own Call and vault reference.
        brain = copy(provider)
        brain.vault, brain.origin = self.vault, self.origin
        has_guard = hasattr(brain, "guard")
        is_local = _is_local_chat_brain(brain)
        if hasattr(brain, "log_usage"):
            brain.log_usage = False
        self._prepare(brain, request, provider is self.primary)
        if has_guard:
            brain.guard = lambda: stream.check_awaited()
        stream = InterruptibleReply(request.stream(brain), lambda: self._check_current(ticket),
                                    getattr(brain, "leave", None))
        reserves_allowance = has_guard and not is_local
        month = self.controls.allowance.reserve(self.controls.policy) if reserves_allowance else None
        try:
            self._check_current(ticket)
        except BrainError:
            if not is_local:
                self.controls.allowance.settle(month, 0.0)
            raise
        self.controls.measurement.sent()
        sent_at = time.perf_counter()
        pending: list[Action] = []
        outcome, is_uncharged = "interrupted", False
        try:
            for action in stream:
                self.last, self.earlier = brain.last, tuple(turn.charged)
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
            is_uncharged = outcome in ("auth", "quota") or error.is_uncharged and not brain.last.cut
            raise
        finally:
            stream.close()
            ended = left_call(brain.last, sent_at) if stream.is_abandoned else brain.last
            self.last, self.earlier = ended, tuple(turn.charged)
            # A chat planner notes a request before it sends it, and sends none once it was left.
            is_uncharged |= stream.is_abandoned and isinstance(brain, ChatBrain) and not self.last.unsettled
            if not is_uncharged:
                turn.ended(self.last)
            event = event_for(self.last, outcome, request.picture is not None)
            self.controls.measurement.model(event)
            cost = event.cost_usd or 0.0 if is_uncharged else settled(self.last)
            if not is_local:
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


def _has_something_to_work_out(request: Request, is_chosen: bool = False) -> bool:
    return afterthought.is_called_for(request.history, request.notes, request.snapshot, is_chosen)


def _is_local_chat_brain(brain: Brain) -> bool:
    """Whether a planner is a local ChatBrain on a verified loopback endpoint."""
    return (
        isinstance(brain, ChatBrain)
        and not brain.cloud
        and local_endpoint.is_trusted_local_endpoint(brain.base_url)
    )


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
        """The model this planner is actually using for the current request, not the configured one."""
        routing = Routing(self.controls.policy, self.controls.allowance.path, self.primary.model,
                          account_for(self.primary.provider), self.primary.provider)

        return routing.own_model(self.tier or FAST)

    @property
    def reasoning(self) -> bool:
        """Whether this planner's turns already ask the model to think."""
        return self.controls.policy.reasoning

    def record_outcome(self, progress: Progress) -> None:
        """Exclude cancelled requests and unverified planner claims from learning."""
        if not self.controls.policy.adaptive or not self.controls.current():
            return

        outcome = verified_outcome(progress)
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
             picture: str | None = None, system: str | None = None,
             tier: str | None = None) -> Iterator[Action]:
        """Advertise image and conversation support only when the primary accepts them."""
        request = Request(lang, transcript, snap, history, notes, conversation, picture, system,
                          self._request_tier(tier))
        return self._run(request)
