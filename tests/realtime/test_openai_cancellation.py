from __future__ import annotations

import threading
from collections.abc import Callable

from runtime.realtime.enums import EventKind
from runtime.realtime.openai import OpenAIRealtime
from runtime.realtime.schema import RealtimeEvent
from tests.support.openai_session import FakeSocket, MODEL, SETUP, _event, _opened

BLOCKING_TIMEOUT_SECONDS = 2.0
Tool = Callable[[], None]


class BlockingSendSocket(FakeSocket):
    def __init__(self) -> None:
        super().__init__()
        self.entered = threading.Event()
        self.release = threading.Event()
        self.should_block = False

    def send(self, text: str, timeout: float) -> None:
        if self.should_block:
            self.should_block = False
            self.entered.set()
            self.release.wait(BLOCKING_TIMEOUT_SECONDS)

        super().send(text, timeout)


def _blocking_backend() -> tuple[OpenAIRealtime, BlockingSendSocket]:
    socket = BlockingSendSocket()
    backend = OpenAIRealtime(lambda url, headers: socket, "test-key", MODEL)
    backend.open(SETUP)
    socket.sent.clear()
    return backend, socket


def test_suppression_during_a_blocked_item_send_prevents_a_stale_continuation() -> None:
    backend, socket = _blocking_backend()
    socket.should_block = True
    sender = threading.Thread(target=backend.answer_tool, args=("call-1", "done"))
    sender.start()
    assert socket.entered.wait(BLOCKING_TIMEOUT_SECONDS)
    suppressed = threading.Event()

    def suppress() -> None:
        backend.suppress_response()
        suppressed.set()

    suppressor = threading.Thread(target=suppress)
    suppressor.start()
    assert suppressed.wait(BLOCKING_TIMEOUT_SECONDS)
    socket.release.set()
    sender.join(BLOCKING_TIMEOUT_SECONDS)
    suppressor.join(BLOCKING_TIMEOUT_SECONDS)

    assert not sender.is_alive()
    assert not suppressor.is_alive()
    assert [event["type"] for event in socket.sent] == ["conversation.item.create"]


def test_direct_cancel_during_a_blocked_item_send_prevents_a_stale_continuation() -> None:
    backend, socket = _blocking_backend()
    socket.should_block = True
    sender = threading.Thread(target=backend.answer_tool, args=("call-1", "done"))
    sender.start()
    assert socket.entered.wait(BLOCKING_TIMEOUT_SECONDS)

    backend.cancel_response()
    socket.release.set()
    sender.join(BLOCKING_TIMEOUT_SECONDS)

    assert not sender.is_alive()
    types = [event["type"] for event in socket.sent]
    assert "conversation.item.create" in types
    assert "response.cancel" in types
    assert "response.create" not in types


def test_concurrent_tool_answers_create_only_one_response() -> None:
    backend, socket, _ = _opened()
    workers = 8
    barrier = threading.Barrier(workers)

    def answer(index: int) -> None:
        barrier.wait(BLOCKING_TIMEOUT_SECONDS)
        backend.answer_tool(f"call-{index}", "done")

    threads = [threading.Thread(target=answer, args=(index,)) for index in range(workers)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(BLOCKING_TIMEOUT_SECONDS)

    assert all(not thread.is_alive() for thread in threads)
    types = [event["type"] for event in socket.sent]
    assert types.count("response.create") == 1
    assert types.count("conversation.item.create") == workers


def test_concurrent_flushes_create_only_one_response() -> None:
    backend, socket, _ = _opened()
    jobs: list[Tool] = []
    backend.set_dispatch(jobs.append)
    socket.pending.append(_event("response.created"))
    backend.poll(0.0)
    backend.answer_tool("call-1", "done")
    socket.pending.append(_event("response.done", response={"status": "completed"}))
    assert backend.poll(0.0) == [RealtimeEvent(EventKind.TURN_DONE)]
    assert len(jobs) == 1
    workers = 8
    barrier = threading.Barrier(workers)

    def flush() -> None:
        barrier.wait(BLOCKING_TIMEOUT_SECONDS)
        backend.flush_turn()

    threads = [threading.Thread(target=flush) for _ in range(workers)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(BLOCKING_TIMEOUT_SECONDS)
    assert all(not thread.is_alive() for thread in threads)

    types = [event["type"] for event in socket.sent]
    assert types.count("response.create") == 1


def test_an_item_crossing_cancellation_and_a_new_server_turn_cannot_continue() -> None:
    backend, socket = _blocking_backend()
    socket.should_block = True
    sender = threading.Thread(target=backend.answer_tool, args=("old", "done"))
    sender.start()
    try:
        assert socket.entered.wait(BLOCKING_TIMEOUT_SECONDS)
        backend.suppress_response()
        socket.pending.extend([_event("response.done", response={"status": "cancelled"}),
                               _event("response.created"),
                               _event("response.done", response={"status": "completed"})])
        backend.poll(0.0)
    finally:
        socket.release.set()
        sender.join(BLOCKING_TIMEOUT_SECONDS)
    assert [event["type"] for event in socket.sent] == ["conversation.item.create"]


def test_a_failed_send_between_polls_reports_the_closed_session_once() -> None:
    import pytest
    from runtime.realtime.schema import RealtimeError

    backend, socket, _ = _opened()
    socket.is_broken = True
    with pytest.raises(RealtimeError):
        backend.send_audio(b"sample")
    assert backend.poll(0.0) == [RealtimeEvent(EventKind.CLOSED)]
    assert backend.poll(0.0) == []


def test_suppression_replaces_a_late_tool_payload_with_interruption() -> None:
    backend, socket, _ = _opened()
    backend.suppress_response()
    backend.answer_tool("stale", "done")
    assert socket.sent[0]["item"]["output"] == "interrupted"
    assert len(socket.sent) == 1
