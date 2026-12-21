from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from .schema import RealtimeBackend

if TYPE_CHECKING:
    from ..host.schema import Host
    from .build import ServiceParts

GEMINI = "gemini"
OPENAI = "openai"
BACKENDS = (GEMINI, OPENAI)
GEMINI_KEY = "GEMINI_API_KEY"
OPENAI_KEY = "OPENAI_API_KEY"
BackendFactory = Callable[[str, str], RealtimeBackend]


def backend(setting: str, key: str) -> RealtimeBackend:
    """Construct the selected backend; tests inject their own factory at build time."""
    if setting == GEMINI:
        from ..host.gemini_socket import open_socket
        from .gemini import GeminiLive

        return GeminiLive(open_socket=open_socket, api_key=key)

    from ..host.websocket import open_socket as open_websocket
    from .openai import OpenAIRealtime

    return OpenAIRealtime(open_socket=open_websocket, api_key=key, model="")


@dataclass(frozen=True)
class BuildRequest:
    setting: str
    host: Host
    parts: ServiceParts
    make_backend: BackendFactory = backend
