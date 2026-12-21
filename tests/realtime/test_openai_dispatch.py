from __future__ import annotations

from collections.abc import Callable

from runtime.realtime import settings
from runtime.realtime.enums import EventKind
from runtime.realtime.openai import OpenAIRealtime
from runtime.realtime.schema import RealtimeEvent
from tests.support.openai_session import FakeSocket, _event, _opened

Tool = Callable[[], None]


def _capture(backend: OpenAIRealtime) -> list[Tool]:
    jobs: list[Tool] = []
    backend.set_dispatch(jobs.append)
    return jobs


def _tool_event() -> str:
    return _event("response.function_call_arguments.done", call_id="call-1",
                  name="do", arguments="{}")


def _deferred_request(backend: OpenAIRealtime, socket: FakeSocket, jobs: list[Tool]) -> None:
    socket.pending.append(_event("response.created"))
    backend.poll(0.0)
    backend.answer_tool("call-1", "done")
    socket.pending.append(_event("response.done", response={"status": "completed"}))
    assert backend.poll(0.0) == [RealtimeEvent(EventKind.TURN_DONE)]
    assert len(jobs) == 1


def test_receive_triggered_interrupted_answer_is_dispatched_instead_of_sent_inline() -> None:
    backend, socket, _ = _opened()
    jobs = _capture(backend)
    backend.cancel_response()
    socket.pending.append(_tool_event())

    assert backend.poll(0.0) == []

    assert [event["type"] for event in socket.sent] == ["response.cancel"]
    assert len(jobs) == 1
    jobs[0]()
    assert [event["type"] for event in socket.sent] == [
        "response.cancel", "conversation.item.create",
    ]
    assert socket.sent[-1]["item"]["output"] == settings.result("interrupted")


def test_idle_poll_does_not_dispatch_a_job() -> None:
    backend, socket, _ = _opened()
    jobs = _capture(backend)

    assert backend.poll(0.0) == []
    socket.pending.append(_event("input_audio_buffer.speech_started"))
    assert backend.poll(0.0) == [RealtimeEvent(EventKind.SPEECH_STARTED)]

    assert jobs == []


def test_poll_dispatches_a_deferred_continuation_and_rechecks_cancellation() -> None:
    backend, socket, _ = _opened()
    jobs = _capture(backend)
    _deferred_request(backend, socket, jobs)

    assert [event["type"] for event in socket.sent] == ["conversation.item.create"]
    backend.suppress_response()
    jobs[0]()

    assert [event["type"] for event in socket.sent] == ["conversation.item.create"]


def test_queued_continuation_rechecks_eligibility_and_never_duplicates() -> None:
    backend, socket, _ = _opened()
    jobs = _capture(backend)
    _deferred_request(backend, socket, jobs)
    backend.begin_turn()

    jobs[0]()
    assert [event["type"] for event in socket.sent] == ["conversation.item.create"]
    backend.flush_turn()
    jobs[0]()

    assert [event["type"] for event in socket.sent] == [
        "conversation.item.create", "response.create",
    ]


def test_suppress_response_suppresses_pending_tool_calls_without_sending() -> None:
    backend, socket, _ = _opened()
    socket.pending.append(_event("response.created"))
    backend.poll(0.0)
    socket.pending.append(_tool_event())
    assert backend.poll(0.0) == []

    backend.suppress_response()
    assert socket.sent == []
    socket.pending.append(_event("response.done", response={"status": "completed"}))
    assert backend.poll(0.0) == [RealtimeEvent(EventKind.TURN_DONE)]

    assert socket.sent == []


def test_direct_cancel_response_still_sends_cancel_immediately() -> None:
    backend, socket, _ = _opened()

    backend.suppress_response()
    assert socket.sent == []
    backend.cancel_response()

    assert socket.sent == [{"type": "response.cancel"}]


def test_delayed_interrupted_answer_is_dropped_after_suppression() -> None:
    backend, socket, _ = _opened()
    jobs = _capture(backend)
    backend.cancel_response()
    socket.pending.append(_tool_event())
    backend.poll(0.0)
    assert len(jobs) == 1

    backend.suppress_response()
    jobs[0]()

    assert [event["type"] for event in socket.sent] == ["response.cancel"]


def test_queued_interrupted_answer_does_not_continue_after_new_text() -> None:
    backend, socket, _ = _opened()
    jobs = _capture(backend)
    backend.cancel_response()
    socket.pending.append(_tool_event())
    backend.poll(0.0)

    backend.send_text("resume")
    jobs[0]()

    assert [event["type"] for event in socket.sent] == [
        "response.cancel", "conversation.item.create", "response.create",
    ]
