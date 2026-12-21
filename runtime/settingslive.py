from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, ContextManager, Protocol, runtime_checkable

from . import conversationstatus, wire
from .mem import apply_idle_release

if TYPE_CHECKING:
    from .server import Server


@runtime_checkable
class InvalidatableConnection(Protocol):
    lock: ContextManager[object]

    def invalidate(self) -> None:
        """Retire results bound to this connection."""


@runtime_checkable
class ConnectionOwner(Protocol):
    connection: InvalidatableConnection | None


def _connection_of(service: object) -> InvalidatableConnection | None:
    if not isinstance(service, ConnectionOwner):
        return None

    return service.connection


def _invalidate_connection(service: object) -> None:
    connection = _connection_of(service)
    if connection is None:
        return

    with connection.lock:
        connection.invalidate()


def invalidate_after_key_store(send: Callable[[object], object],
                               service: object) -> Callable[[object], object]:
    """Retire the running connection under its lock before a successful key store reply is sent."""
    def reply(answer: object) -> object:
        if isinstance(answer, wire.AccountsChanged):
            _invalidate_connection(service)

        return send(answer)

    return reply


def apply_settings(server: Server, changes: wire.Changes) -> None:
    """Persist a client change and apply it to the running service."""
    with server._settings_lock:
        previous = server._settings.read()
        settings = _store_settings(server, changes)
        should_retry = _update_conversation_status(server, changes, previous)

        if settings.idle_release != previous.idle_release:
            apply_idle_release(server._service, settings.idle_release)

        set_language = getattr(server._service, "request_language", None)
        if settings.language != previous.language and set_language is not None:
            set_language(settings.language)

        restart = getattr(server._service, "restart", None)
        current_listener = (settings.conversation, settings.activation, settings.hold_key, settings.language)
        previous_listener = (previous.conversation, previous.activation, previous.hold_key, previous.language)
        if restart is not None and (current_listener != previous_listener or should_retry):
            restart()

        server._send(wire.SettingsChanged(conversationstatus.present(settings, server._conversation_status)))


def _update_conversation_status(server: Server, changes: wire.Changes,
                                previous: wire.Settings) -> bool:
    """Clear a recorded failure on a conversation change and report whether to retry it."""
    if changes.conversation is None:
        return False

    status = server._conversation_status
    should_retry = status.has_failed(previous) and changes.conversation == previous.conversation
    status.clear()

    return should_retry


def _store_settings(server: Server, changes: wire.Changes) -> wire.Settings:
    connection = _connection_of(server._service)
    if connection is None or (changes.cloud is None and changes.account is None):
        return server._settings.apply(changes)
    with connection.lock:
        connection.invalidate()
        return server._settings.apply(changes)
