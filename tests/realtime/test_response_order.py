from runtime.realtime.enums import EventKind
from tests.support.openai_session import _event, _opened


def _tool() -> str:
    return _event("response.function_call_arguments.done", call_id="last", name="act", arguments="{}")


def test_stop_with_done_never_sends_an_early_continuation() -> None:
    backend, socket, _ = _opened()
    socket.pending.append(_event("response.created"))
    backend.poll(0.0)
    backend.answer_tool("first", "ok")
    socket.pending.extend([_event("response.done", response={"status": "completed"}),
                           _event("conversation.item.input_audio_transcription.completed", transcript="stop it")])
    backend.poll(0.0)
    backend.begin_turn()
    backend.cancel_response()
    backend.flush_turn()
    assert [item["type"] for item in socket.sent] == ["conversation.item.create", "response.cancel"]


def test_deferred_continuation_waits_for_the_last_async_tool() -> None:
    backend, socket, _ = _opened()
    socket.pending.append(_event("response.created"))
    backend.poll(0.0)
    backend.answer_tool("first", "ok")
    socket.pending.extend([_tool(), _event("response.done", response={"status": "completed"})])
    backend.poll(0.0)
    backend.begin_turn()
    backend.flush_turn()
    backend.begin_turn()
    backend.answer_tool("last", "ok")
    backend.flush_turn()
    assert [item["type"] for item in socket.sent] == [
        "conversation.item.create", "conversation.item.create", "response.create",
    ]


def test_late_cancelled_tool_never_reaches_the_agent() -> None:
    backend, socket, _ = _opened()
    backend.cancel_response()
    backend.begin_turn()
    backend.flush_turn()
    socket.pending.extend([_tool(), _event("response.done", response={"status": "completed"})])
    assert [event.kind for event in backend.poll(0.0)] == [EventKind.TURN_DONE]
    assert [item["type"] for item in socket.sent] == ["response.cancel", "conversation.item.create"]


def test_server_vad_overlap_preserves_the_session_and_retries_only_the_request() -> None:
    backend, socket, _ = _opened()
    backend.send_text("hello")
    socket.pending.append(_event("error", error={"code": "conversation_already_has_active_response"}))
    assert backend.poll(0.0) == []
    assert len(socket.sent) == 2
    socket.pending.append(_event("response.done", response={"status": "completed"}))
    backend.poll(0.0)
    assert [item["type"] for item in socket.sent] == ["conversation.item.create", "response.create", "response.create"]


def test_explicit_error_code_takes_precedence_over_cancel_message() -> None:
    backend, socket, _ = _opened()
    socket.pending.append(_event("error", error={"code": "invalid_value", "message": "no active response found"}))
    assert [event.kind for event in backend.poll(0.0)] == [EventKind.FAILED]


def test_cancelling_before_created_discards_late_audio_and_partial_arguments() -> None:
    backend, socket, _ = _opened()
    backend.cancel_response()
    socket.pending.extend([_event("response.created"), _event("response.audio.delta", delta="AAE="),
                           _event("response.function_call_arguments.done", call_id="call", name="act", arguments="{"),
                           _event("response.done", response={"status": "cancelled"})])
    assert [event.kind for event in backend.poll(0.0)] == [EventKind.TURN_DONE]


def test_ready_arguments_are_held_until_the_server_finishes_successfully() -> None:
    backend, socket, _ = _opened()
    socket.pending.extend([_event("response.created"), _tool()])
    assert backend.poll(0.0) == []
    socket.pending.append(_event("response.done", response={"status": "incomplete"}))
    assert [event.kind for event in backend.poll(0.0)] == [EventKind.TURN_DONE]
    socket.pending.extend([_event("response.created"), _tool(),
                           _event("response.done", response={"status": "completed"})])
    assert [event.kind for event in backend.poll(0.0)] == [EventKind.TOOL_CALL, EventKind.TURN_DONE]


def test_new_text_survives_cancellation_without_releasing_old_calls() -> None:
    for status in ("completed", "cancelled"):
        backend, socket, _ = _opened()
        socket.pending.extend([_event("response.created"), _tool()])
        backend.poll(0.0)
        backend.cancel_response()
        backend.send_text("resume")
        socket.pending.append(_event("response.done", response={"status": status}))
        assert [event.kind for event in backend.poll(0.0)] == [EventKind.TURN_DONE]
        assert [item["type"] for item in socket.sent].count("response.create") == 1


def test_delayed_cancel_error_cannot_release_a_new_request() -> None:
    backend, socket, _ = _opened()
    backend.cancel_response()
    backend.send_text("resume")
    socket.pending.append(_event("error", error={"code": "response_cancel_not_active"}))
    backend.poll(0.0)
    backend.answer_tool("first", "ok")
    assert [item["type"] for item in socket.sent].count("response.create") == 1


def test_missing_status_cannot_release_calls_and_failed_turns_report_failure() -> None:
    backend, socket, _ = _opened()
    socket.pending.extend([_event("response.created"), _tool(), _event("response.done")])
    assert all(event.kind != EventKind.TOOL_CALL for event in backend.poll(0.0))
    socket.pending.append(_event("response.done", response={"status": "failed"}))
    assert [event.kind for event in backend.poll(0.0)] == [EventKind.FAILED]
