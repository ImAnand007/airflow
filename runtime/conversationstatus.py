from __future__ import annotations

from collections.abc import Mapping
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
            discard_stale_warning(server, data, settings)
            return

        send_warning(server, data)
        server._send(wire.SettingsChanged(present(settings, server._conversation_status)))


def discard_stale_warning(server: Server, data: Mapping[str, object], settings: wire.Settings) -> None:
    """Drop the warning a previous provider's failure left for a later flush."""
    provider = _event_provider(data)
    message = _event_message(data)
    if provider is None or provider == "off" or provider == settings.conversation or not message:
        return

    service = server._service
    if service is None:
        return

    warnings = getattr(service, "warnings", None)
    if not isinstance(warnings, list):
        return

    with server._warnings_lock:
        for index in range(len(warnings) - 1, server._warned - 1, -1):
            if warnings[index] == message:
                del warnings[index]
                return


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
    if server._service is not None:
        server._flush_warnings()
        return

    server._send(wire.Warning(_event_message(data)))


def _event_provider(data: Mapping[str, object]) -> str | None:
    provider = data.get("conversation")
    return provider if isinstance(provider, str) and provider else None


def _event_message(data: Mapping[str, object]) -> str:
    message = data.get("message")
    return message if isinstance(message, str) else ""
