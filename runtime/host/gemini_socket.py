from __future__ import annotations

from . import websocket
from .failure import KEY_FAILURE, SocketFailure
from .websocket import MESSAGE_TYPE_DATA, MESSAGE_TYPE_STRING, Socket as MacSocket

__all__ = ["MESSAGE_TYPE_DATA", "MESSAGE_TYPE_STRING", "MacSocket", "open_socket"]

ENDPOINT_URL = "wss://generativelanguage.googleapis.com/v1beta/interactions/live"
API_KEY_HEADER = "x-goog-api-key"
INVALID_API_KEY = "invalid api key"


def _validate_api_key(api_key: str) -> str:
    """Return the key when it is a single printable token, else fail closed."""
    if not isinstance(api_key, str) or not api_key:
        raise SocketFailure(INVALID_API_KEY, KEY_FAILURE)

    for character in api_key:
        if character.isspace() or not character.isprintable():
            raise SocketFailure(INVALID_API_KEY, KEY_FAILURE)

    return api_key


def _open_with_foundation(foundation: object, api_key: str) -> MacSocket:
    """Open the socket over a Foundation object, used by the socket tests."""
    headers = {API_KEY_HEADER: _validate_api_key(api_key)}
    return websocket.open_with_foundation(foundation, ENDPOINT_URL, headers)


def open_socket(api_key: str) -> MacSocket:
    """Open the experimental Gemini WebSocket without loading Foundation until called."""
    headers = {API_KEY_HEADER: _validate_api_key(api_key)}
    return websocket.open_socket(ENDPOINT_URL, headers)
