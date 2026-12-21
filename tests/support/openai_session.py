from __future__ import annotations

import json

from runtime.realtime.openai import OpenAIRealtime
from runtime.realtime.schema import SessionSetup, ToolSpec

MODEL = "gpt-realtime"
SETUP = SessionSetup(
    instructions="be brief",
    tools=(ToolSpec(name="do", description="do it", parameters={"type": "object"}),),
)


class FakeSocket:
    def __init__(self) -> None:
        self.sent: list[dict[str, object]] = []
        self.pending: list[str] = []
        self.closed = 0
        self.is_broken = False

    def send(self, text: str, timeout: float) -> None:
        if self.is_broken:
            raise OSError("broken")

        self.sent.append(json.loads(text))

    def receive(self, timeout: float) -> str:
        if self.is_broken:
            raise OSError("broken")

        if self.pending:
            return self.pending.pop(0)

        raise TimeoutError("empty")

    def close(self) -> None:
        self.closed += 1


class Opener:
    def __init__(self, socket: FakeSocket) -> None:
        self.socket = socket
        self.calls: list[tuple[str, dict[str, str]]] = []

    def __call__(self, url: str, headers: dict[str, str]) -> FakeSocket:
        self.calls.append((url, headers))
        return self.socket


def _opened() -> tuple[OpenAIRealtime, FakeSocket, Opener]:
    socket = FakeSocket()
    opener = Opener(socket)
    backend = OpenAIRealtime(opener, "test-key", MODEL)
    backend.open(SETUP)
    socket.sent.clear()
    return backend, socket, opener


def _event(event_name: str, **fields: object) -> str:
    return json.dumps({"type": event_name, **fields})
