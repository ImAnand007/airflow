from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from . import wire

if TYPE_CHECKING:
    from .server import Server


@dataclass
class ConversationStatus:
    failed_provider: str | None = None

    def has_failed(self, settings: wire.Settings) -> bool:
        """Whether the selected conversation is the provider that failed."""
        return (self.failed_provider is not None
                and settings.conversation != "off"
                and self.failed_provider == settings.conversation)

    def mark_failed(self, provider: object, settings: wire.Settings) -> bool:
        """Record a failure only when it names the provider currently selected."""
        if not isinstance(provider, str) or provider == "off" or provider != settings.conversation:
            return False
        self.failed_provider = provider
        return True

    def clear(self) -> bool:
        """Forget the failure and report whether one was recorded."""
        was_failed = self.failed_provider is not None
        self.failed_provider = None
        return was_failed


def present(settings: wire.Settings, status: ConversationStatus) -> wire.Settings:
    """Return the settings record with the transient conversation failure flag."""
    if status.has_failed(settings):
        return replace(settings, conversation_failed=True)
    if settings.conversation_failed is None:
        return settings
    return replace(settings, conversation_failed=None)


def handle_failure(server: Server, data: dict) -> None:
    """Warn once about a failed conversation and keep the selected provider for a retry."""
    with server._settings_lock:
        send_warning(server, data)
        settings = server._settings.read()
        if not server._conversation_status.mark_failed(data.get("conversation"), settings):
            return
        server._send(wire.SettingsChanged(present(settings, server._conversation_status)))


def handle_started(server: Server, data: dict) -> None:
    """Clear the failure flag when the selected conversation starts successfully."""
    with server._settings_lock:
        settings = server._settings.read()
        provider = data.get("conversation")
        if provider != settings.conversation or settings.conversation == "off":
            return
        if server._conversation_status.failed_provider != provider:
            return
        server._conversation_status.clear()
        server._send(wire.SettingsChanged(present(settings, server._conversation_status)))


def send_warning(server: Server, data: dict) -> None:
    """Send the failure warning once, directly or from the service's warning list."""
    if server._service is not None:
        server._flush_warnings()
        return
    message = data.get("message")
    server._send(wire.Warning(message if isinstance(message, str) else ""))
