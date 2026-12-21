from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from . import wire
from .realtime import codes
from .realtime.tap import ENDED_MESSAGES

if TYPE_CHECKING:
    from .server import Server

DEDICATED_WARNING_MESSAGES = frozenset((*codes.ALL_CODES, *ENDED_MESSAGES.values()))


def is_dedicated_warning(message: str) -> bool:
    """Whether the message is a live conversation failure code or ended message."""
    return message in DEDICATED_WARNING_MESSAGES


def is_generic_warning(message: str) -> bool:
    """Whether the message is a warning delivered through the normal warning flush."""
    return message not in DEDICATED_WARNING_MESSAGES


@dataclass
class ConversationStatus:
    failed_provider: str | None = None

    def has_failed(self, settings: wire.Settings) -> bool:
        """Whether the selected conversation is the provider that failed."""
        return (
            self.failed_provider is not None
            and settings.conversation != "off"
            and self.failed_provider == settings.conversation
        )

    def mark_failed(self, provider: str | None, settings: wire.Settings) -> bool:
        """Record a failure only when it names the provider currently selected."""
        if provider is None or provider == "off" or provider != settings.conversation:
            return False

        self.failed_provider = provider

        return True

    def clear(self) -> None:
        """Forget the recorded provider failure."""
        self.failed_provider = None


def present(settings: wire.Settings, status: ConversationStatus) -> wire.Settings:
    """Return the settings record with the transient conversation failure flag."""
    if status.has_failed(settings):
        return replace(settings, conversation_failed=True)

    if settings.conversation_failed is None:
        return settings

    return replace(settings, conversation_failed=None)


def handle_failure(server: Server, data: Mapping[str, object]) -> None:
    """Warn once about a failed conversation and keep the selected provider for a retry."""
    with server._settings_lock:
        settings = server._settings.read()
        if not server._conversation_status.mark_failed(_event_provider(data), settings):
            return

        send_warning(server, data)
        server._send(wire.SettingsChanged(present(settings, server._conversation_status)))


def handle_started(server: Server, data: Mapping[str, object]) -> None:
    """Clear the failure flag when the selected conversation starts successfully."""
    with server._settings_lock:
        settings = server._settings.read()
        if _event_provider(data) != settings.conversation or not server._conversation_status.has_failed(settings):
            return

        server._conversation_status.clear()
        server._send(wire.SettingsChanged(present(settings, server._conversation_status)))


def send_warning(server: Server, data: Mapping[str, object]) -> None:
    """Send the failure warning once, directly or from the service's warning list."""
    message = _event_message(data)
    if is_dedicated_warning(message) or server._service is None:
        server._send(wire.Warning(message))

    if server._service is not None:
        server._flush_warnings()


def _event_provider(data: Mapping[str, object]) -> str | None:
    provider = data.get("conversation")
    return provider if isinstance(provider, str) and provider else None


def _event_message(data: Mapping[str, object]) -> str:
    message = data.get("message")
    return message if isinstance(message, str) else ""
