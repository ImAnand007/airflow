from __future__ import annotations

from typing import TYPE_CHECKING

from . import conversationstatus, wire
from .mem import apply_idle_release

if TYPE_CHECKING:
    from .server import Server


def apply_settings(server: Server, changes: wire.Changes) -> None:
    """Persist a client change and apply it to the running service."""
    with server._settings_lock:
        previous = server._settings.read()
        settings = _store_settings(server, changes)
        retry = _update_conversation_status(server, changes, previous, settings)
        if settings.idle_release != previous.idle_release:
            apply_idle_release(server._service, settings.idle_release)
        set_language = getattr(server._service, "request_language", None)
        if settings.language != previous.language and set_language is not None:
            set_language(settings.language)
        restart = getattr(server._service, "restart", None)
        current_listener = (settings.conversation, settings.activation, settings.hold_key, settings.language)
        previous_listener = (previous.conversation, previous.activation, previous.hold_key, previous.language)
        if restart is not None and (current_listener != previous_listener or retry):
            restart()
        server._send(wire.SettingsChanged(conversationstatus.present(settings, server._conversation_status)))


def _update_conversation_status(server: Server, changes: wire.Changes,
                                previous: wire.Settings, settings: wire.Settings) -> bool:
    status = server._conversation_status
    if changes.conversation is None:
        return False
    was_failed = status.failed_provider == previous.conversation and previous.conversation != "off"
    status.clear()
    return was_failed and changes.conversation == settings.conversation


def _store_settings(server: Server, changes: wire.Changes) -> wire.Settings:
    connection = getattr(server._service, "connection", None)
    if connection is None or (changes.cloud is None and changes.account is None):
        return server._settings.apply(changes)
    with connection.lock:
        connection.invalidate()
        return server._settings.apply(changes)
