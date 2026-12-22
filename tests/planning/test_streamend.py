from __future__ import annotations

import json
import threading
from collections.abc import Callable, Iterator

import httpcore
import httpx
import pytest

from runtime.planner import ChatBrain

WAIT_IN_SECONDS = 5.0
READER = "planner-stream-end"
HEAD = b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nTransfer-Encoding: chunked\r\n\r\n"
TAIL = b"0\r\n\r\n"


def chunk(line: str) -> bytes:
    said = line.encode() + b"\n\n"

    return b"%x\r\n%s\r\n" % (len(said), said)


def reply(text: str) -> list[bytes]:
    ended = {"choices": [{"delta": {}, "finish_reason": "stop"}]}
    events = ({"choices": [{"delta": {"content": text}}]}, ended)

    return [HEAD, *(chunk("data: " + json.dumps(event)) for event in events), chunk("data: [DONE]"), TAIL]


class Socket(httpcore.NetworkStream):
    def __init__(self, server: Server) -> None:
        self.server, self.waiting = server, []
        self.is_closed = False

    def read(self, max_bytes: int, timeout: float | None = None) -> bytes:
        if self.waiting == [TAIL]:
            self.server.is_waited_out = not self.server.may_end.wait(WAIT_IN_SECONDS)

        return self.waiting.pop(0) if self.waiting else b""

    def write(self, buffer: bytes, timeout: float | None = None) -> None:
        if buffer.startswith(b"POST"):
            self.waiting = reply(self.server.text)

    def close(self) -> None:
        self.is_closed = True

    def start_tls(self, *settings: object, **options: object) -> Socket:
        return self

    def get_extra_info(self, info: str) -> object:
        return None


class Server(httpcore.NetworkBackend):
    def __init__(self, text: str) -> None:
        self.text, self.sockets = text, []
        self.is_waited_out = False
        self.may_end = threading.Event()
        self.may_end.set()

    def connect_tcp(self, *address: object, **options: object) -> Socket:
        self.sockets.append(Socket(self))

        return self.sockets[-1]


class Transport(httpx.HTTPTransport):
    def __init__(self, server: Server) -> None:
        super().__init__()
        self._pool = httpcore.ConnectionPool(network_backend=server, keepalive_expiry=WAIT_IN_SECONDS)


@pytest.fixture
def server() -> Iterator[Server]:
    made = Server("press #1\nlook")
    yield made
    made.may_end.set()
    wait_for_readers()


def brain_of(server: Server) -> ChatBrain:
    brain = ChatBrain("openrouter", model="some/model", api_key="fake")
    brain.http.close()
    brain.http = httpx.Client(transport=Transport(server))
    brain.log_usage = False

    return brain


def take_lines(brain: ChatBrain, most: int) -> list[str]:
    """What a turn does with a reply: take some lines and leave."""
    plan = brain.plan("en", "press it", None, [])
    taken = [next(plan).line() for _ in range(most)]
    plan.close()

    return taken


def wait_for_readers() -> None:
    for thread in threading.enumerate():
        if thread.name == READER:
            thread.join(WAIT_IN_SECONDS)


@pytest.mark.parametrize("guard", [None, lambda: None], ids=["free", "guarded"])
def test_the_turns_of_a_task_share_one_connection(server: Server, guard: Callable[[], None] | None) -> None:
    brain = brain_of(server)
    brain.guard = guard

    for _ in range(3):
        assert take_lines(brain, 2) == ["press #1", "look"]
        wait_for_readers()

    assert len(server.sockets) == 1


def test_a_server_that_does_not_end_the_stream_holds_no_turn(server: Server) -> None:
    server.may_end.clear()

    assert take_lines(brain_of(server), 2) == ["press #1", "look"]

    assert not server.is_waited_out and not server.sockets[0].is_closed


def test_a_reply_left_before_its_end_is_closed_at_once(server: Server) -> None:
    take_lines(brain_of(server), 1)

    assert server.sockets[0].is_closed
