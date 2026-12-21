from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from .. import preferences
from ..guide.gate import GUIDE_MODE
from ..guide.request import is_guide_request
from . import access
from .context import RecallRequest, recall_note
from .schema import Scope, app_scope, global_scope


class ConversationWindow(Protocol):
    messages: list[dict]

    def reset(self) -> None: ...


@dataclass(frozen=True)
class RecallTurn:
    bundle_id: str
    is_private: bool
    is_blind: bool
    is_guided: bool
    is_dry_run: bool
    sees_content: bool
    is_cloud: bool
    is_draft: bool
    accepts_notes: bool
    conversation: ConversationWindow | None = None


class RecallDelivery:
    def __init__(self, command: str, language: str) -> None:
        self.command = command
        self.language = language
        self._bundle: str | None = None
        self._has_original = False
        self._delivered = ""

    def notes(self, turn: RecallTurn) -> list[str]:
        """The recall note for this planner turn, with any withdrawn note reset out of its conversation."""
        self._remember_original(turn.bundle_id)
        note = self._note_for(turn)

        if note != self._delivered:
            self._withdraw(turn.conversation)
            self._delivered = note

        return [note] if note else []

    def _remember_original(self, bundle_id: str) -> None:
        if self._has_original:
            return

        self._bundle = bundle_id
        self._has_original = True

    def _note_for(self, turn: RecallTurn) -> str:
        if not self._is_allowed(turn):
            return ""

        scope = self._scope()
        if scope is None:
            return ""

        return recall_note(RecallRequest(self.command, scope, is_enabled=True))

    def _is_allowed(self, turn: RecallTurn) -> bool:
        if not access.trusted() or not turn.is_cloud or not turn.sees_content:
            return False
        if not turn.accepts_notes or turn.is_draft or turn.is_dry_run:
            return False
        if turn.is_blind or turn.is_private or turn.is_guided:
            return False
        if preferences.mode() == GUIDE_MODE or is_guide_request(self.command, self.language):
            return False

        return turn.bundle_id == self._bundle

    def _scope(self) -> Scope | None:
        if not self._bundle:
            return global_scope()

        try:
            return app_scope(self._bundle)
        except ValueError:
            return None

    def _withdraw(self, conversation: ConversationWindow | None) -> None:
        if not self._delivered or conversation is None:
            return
        if _has_exchange_messages(conversation):
            conversation.reset()


def _has_exchange_messages(conversation: ConversationWindow) -> bool:
    messages = getattr(conversation, "messages", None)
    if not isinstance(messages, list):
        return True

    return any(
        not isinstance(message, dict) or message.get("role") != "system"
        for message in messages
    )
