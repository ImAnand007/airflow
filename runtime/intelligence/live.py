from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from typing import TYPE_CHECKING

from ..actions import Action
from ..conversation import Conversation
from ..planner import PROVIDERS, BrainError, Call, ChatBrain, system_prompt
from ..providers.live_exchange import MODEL, LiveExchange, LiveInterrupted, LiveSocket
from ..revision import Ticket
from .dispatch import Controls
from .request import event_for

if TYPE_CHECKING:
    from ..axtree import Snapshot
    from ..me import Vault

def _open_socket(api_key: str) -> LiveSocket:
    from ..host.gemini_socket import open_socket

    return open_socket(api_key)


def _check_policy(controls: Controls) -> None:
    policy = controls.policy
    if policy.primary != "gemini":
        raise BrainError("Gemini Live requires Gemini as the primary account")
    if policy.gemini_live is not True:
        raise BrainError("Gemini Live is not enabled")
    if policy.model:
        raise BrainError("Gemini Live requires the automatic model")
    if policy.limit_cents:
        raise BrainError("Gemini Live cannot use a monthly API limit")
    if policy.fallback != "none" or controls.backup is not None:
        raise BrainError("Gemini Live cannot use a backup planner")


def _check_enabled(primary: ChatBrain, controls: Controls) -> None:
    if primary.provider != "gemini":
        raise BrainError("Gemini Live requires the Gemini planner")
    if primary.base_url != PROVIDERS["gemini"]["base_url"]:
        raise BrainError("Gemini Live requires the deployed Gemini endpoint")
    if not primary.api_key:
        raise BrainError("Gemini Live requires a Gemini API key")
    _check_policy(controls)


def _sanitised(error: Exception) -> BrainError:
    if isinstance(error, BrainError):
        return error
    return BrainError(f"gemini live: {type(error).__name__}")


def _outcome_for(error: BrainError) -> str:
    return {401: "auth", 403: "auth", 402: "quota", 429: "quota"}.get(error.status_code, "error")


def _elapsed(started: float) -> float:
    return round((time.perf_counter() - started) * 1e3, 1)


class LiveConversation(Conversation):
    def __init__(self, system: str, ticket: Ticket | None = None) -> None:
        super().__init__(system)
        self._ticket = ticket
        self._exchange: LiveExchange | None = None

    def reset(self) -> None:
        """Close and discard this task's exchange, then clear the messages."""
        exchange, self._exchange = self._exchange, None
        try:
            if exchange is not None:
                exchange.close()
        finally:
            super().reset()


class LivePlanner:
    cloud = True
    single_action = True
    model = MODEL

    def __init__(self, primary: ChatBrain, controls: Controls,
                 connect: Callable[[str], LiveSocket] = _open_socket) -> None:
        _check_enabled(primary, controls)
        self.primary = primary
        self.controls = controls
        self.connect = connect
        self.provider = primary.provider
        self.sees_content = primary.sees_content
        self.vault: Vault | None = None
        self.origin: Snapshot | None = None
        self.last = Call()

    def warm(self) -> None:
        """Never open the live socket before a task needs it."""
        return None

    def new_conversation(self) -> LiveConversation:
        """Start the task-specific exchange for one request."""
        return LiveConversation(system_prompt(allow_picture=False), self._ticket())

    def plan(self, lang: str, transcript: str, snap: Snapshot | None, history: list[str],
             notes: list[str] | None = None, conversation: Conversation | None = None) -> Iterator[Action]:
        """Send one turn of the task and yield its single action."""
        ticket = self._conversation_ticket(conversation)
        self._ensure_current(ticket)
        system = system_prompt(allow_picture=False)
        content = self._latest_message(lang, transcript, snap, history, notes, conversation, system)
        call = self.last = Call(provider=self.provider, model=self.model)
        started = time.perf_counter()
        outcome = "interrupted"
        exchange: LiveExchange | None = None
        ephemeral = True
        try:
            self._ensure_current(ticket)
            self.controls.measurement.sent()
            exchange, ephemeral = self._exchange(conversation, ticket)
            action = exchange.next_action(system, content)
            self._ensure_current(ticket)
            if conversation is not None:
                conversation.answered(action.line())
            call.text = action.line()
            call.ms_first_line = _elapsed(started)
            outcome = "ok"
        except LiveInterrupted:
            outcome = "interrupted"
            raise
        except BrainError as error:
            outcome = _outcome_for(error)
            raise
        except Exception as error:
            outcome = "error"
            raise _sanitised(error) from None
        finally:
            try:
                self._finish_exchange(conversation, exchange, ephemeral, outcome)
            finally:
                call.ms_total = _elapsed(started)
                self.controls.measurement.model(event_for(call, outcome, False))
        self._ensure_current(ticket)
        yield action

    def _ticket(self) -> Ticket | None:
        revision = self.controls.revision
        return revision.ticket() if revision is not None else None

    def _conversation_ticket(self, conversation: Conversation | None) -> Ticket | None:
        if isinstance(conversation, LiveConversation):
            return conversation._ticket
        return self._ticket()

    def _is_current(self, ticket: Ticket | None) -> bool:
        if not self.controls.current():
            return False
        revision = self.controls.revision
        return revision is None or ticket is None or revision.is_current(ticket)

    def _ensure_current(self, ticket: Ticket | None) -> None:
        if not self.controls.current():
            raise BrainError("The active account changed")
        revision = self.controls.revision
        if revision is not None and ticket is not None and not revision.is_current(ticket):
            raise BrainError("The request changed")

    def _latest_message(self, lang: str, transcript: str, snap: Snapshot | None, history: list[str],
                        notes: list[str] | None, conversation: Conversation | None, system: str) -> str:
        active = conversation if conversation is not None else Conversation(system)
        messages = active.ask(lang, transcript, snap, history, notes, private=not self.sees_content,
                              values=True, vault=self.vault, cloud=True, origin=self.origin)
        return str(messages[-1]["content"])

    def _exchange(self, conversation: Conversation | None,
                  ticket: Ticket | None) -> tuple[LiveExchange, bool]:
        if isinstance(conversation, LiveConversation):
            if conversation._exchange is None:
                conversation._exchange = self._open_exchange(ticket)
            return conversation._exchange, False
        return self._open_exchange(ticket), True

    def _open_exchange(self, ticket: Ticket | None) -> LiveExchange:
        self._ensure_current(ticket)
        socket: LiveSocket | None = None
        try:
            socket = self.connect(self.primary.api_key)
            return LiveExchange(socket, lambda: self._is_current(ticket))
        except Exception as error:
            if socket is not None:
                socket.close()
            raise _sanitised(error) from None

    def _finish_exchange(self, conversation: Conversation | None, exchange: LiveExchange | None,
                         ephemeral: bool, outcome: str) -> None:
        if exchange is None:
            return
        if not ephemeral and outcome == "ok":
            return
        if isinstance(conversation, LiveConversation) and conversation._exchange is exchange:
            conversation._exchange = None
        exchange.close()
