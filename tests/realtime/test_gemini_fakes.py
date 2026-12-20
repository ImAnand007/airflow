from __future__ import annotations

import json
from collections import deque

from runtime.realtime.gemini import GeminiLive
from runtime.realtime.schema import SessionSetup, ToolSpec

MODEL = "gemini-live-1"
TOOL = ToolSpec("act", "do it", {"type": "object"})


class FakeSocket:
    def __init__(self, incoming: list[str] | None = None) -> None:
        self.incoming = deque(incoming or [])
        self.sent: list[str] = []
        self.closed = False
        self.send_error: Exception | None = None
        self.receive_error: Exception | None = None

    def send(self, text: str, timeout: float) -> None:
        self.sent.append(text)
        if self.send_error is not None:
            raise self.send_error

    def receive(self, timeout: float) -> str:
        if self.receive_error is not None:
            raise self.receive_error
        if not self.incoming:
            raise TimeoutError
        return self.incoming.popleft()

    def close(self) -> None:
        self.closed = True

    @property
    def frames(self) -> list[dict[str, object]]:
        return [json.loads(text) for text in self.sent]


class FakeConnector:
    def __init__(self, incoming: list[str] | None = None, failure: Exception | None = None) -> None:
        self.incoming = list(incoming or [])
        self.failure = failure
        self.keys: list[str] = []
        self.sockets: list[FakeSocket] = []

    def __call__(self, api_key: str) -> FakeSocket:
        self.keys.append(api_key)
        if self.failure is not None:
            raise self.failure
        socket = FakeSocket(self.incoming)
        self.sockets.append(socket)
        return socket

    @property
    def socket(self) -> FakeSocket:
        return self.sockets[-1]


def frame(event_type: str, **fields: object) -> str:
    return json.dumps({"event_type": event_type, **fields})


def make_setup() -> SessionSetup:
    return SessionSetup(instructions="planner instructions", tools=[TOOL], language="es", speaks=True)


def open_backend(connector: FakeConnector) -> GeminiLive:
    live = GeminiLive(connector, "key", MODEL)
    live.open(make_setup())
    return live


def kinds(events: list) -> list[object]:
    return [event.kind for event in events]
