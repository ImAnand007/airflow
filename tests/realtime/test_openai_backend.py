from __future__ import annotations

import base64
import json

import pytest

from runtime.realtime.enums import EventKind
from runtime.realtime.openai import OpenAIRealtime
from runtime.realtime.openaiwire import MALFORMED_CALL_MESSAGE, MALFORMED_EVENT_MESSAGE
from runtime.realtime.schema import RealtimeBackend, RealtimeError, RealtimeEvent
from tests.support.openai_session import FakeSocket, Opener as _Opener, _event, _opened
from tests.support.openai_session import MODEL, SETUP


def _backend(model: str = MODEL, api_key: str = "test-key") -> tuple[OpenAIRealtime, FakeSocket, _Opener]:
    socket = FakeSocket()
    opener = _Opener(socket)
    return OpenAIRealtime(opener, api_key, model), socket, opener


def test_the_openai_backend_satisfies_the_realtime_contract() -> None:
    backend, _, _ = _backend()

    assert isinstance(backend, RealtimeBackend)
    assert (backend.input_rate, backend.output_rate) == (24000, 24000)


def test_open_uses_the_model_in_the_url_and_the_bearer_header() -> None:
    backend, _, opener = _backend()

    backend.open(SETUP)

    assert opener.calls[0] == (
        "wss://api.openai.com/v1/realtime?model=gpt-realtime",
        {"Authorization": "Bearer test-key"},
    )


def test_open_sends_a_session_update_with_tools_formats_and_transcription() -> None:
    backend, socket, _ = _backend()

    backend.open(SETUP)

    assert socket.sent == [{
        "type": "session.update",
        "session": {
            "type": "realtime", "instructions": "be brief",
            "tools": [{"type": "function", "name": "do", "description": "do it",
                       "parameters": {"type": "object"}}],
            "audio": {
                "input": {"format": {"type": "audio/pcm", "rate": 24000},
                          "turn_detection": {"type": "server_vad"}, "transcription": {"model": "whisper-1"}},
                "output": {"format": {"type": "audio/pcm", "rate": 24000}, "voice": "alloy"},
            },
        },
    }]


def test_open_uses_the_configured_model_when_the_argument_is_empty() -> None:
    backend, _, opener = _backend(model="")

    backend.open(SETUP)

    assert opener.calls[0][0] == "wss://api.openai.com/v1/realtime?model=gpt-realtime"


def test_open_raises_when_the_api_key_is_empty() -> None:
    backend, _, _ = _backend(api_key="")

    with pytest.raises(RealtimeError):
        backend.open(SETUP)


def test_open_wraps_a_socket_failure_without_leaking_the_key() -> None:
    def open_socket(url: str, headers: dict[str, str]) -> FakeSocket:
        raise OSError(f"boom {headers}")

    backend = OpenAIRealtime(open_socket, "secret-key", MODEL)

    with pytest.raises(RealtimeError) as raised:
        backend.open(SETUP)

    assert raised.value.__cause__ is None
    assert "secret-key" not in str(raised.value)


def test_send_audio_appends_base64_pcm16() -> None:
    backend, socket, _ = _opened()

    backend.send_audio(b"\x01\x02")

    assert socket.sent == [{"type": "input_audio_buffer.append",
                            "audio": base64.b64encode(b"\x01\x02").decode()}]


def test_send_text_creates_a_user_message_and_asks_for_a_reply() -> None:
    backend, socket, _ = _opened()

    backend.send_text("hola")

    assert socket.sent == [
        {"type": "conversation.item.create",
         "item": {"type": "message", "role": "user",
                  "content": [{"type": "input_text", "text": "hola"}]}},
        {"type": "response.create"},
    ]


def test_send_picture_creates_an_image_message_without_asking_for_a_reply() -> None:
    backend, socket, _ = _opened()

    backend.send_picture(b"\xff\xd8")

    image_url = "data:image/jpeg;base64," + base64.b64encode(b"\xff\xd8").decode()
    assert socket.sent == [
        {"type": "conversation.item.create",
         "item": {"type": "message", "role": "user",
                  "content": [{"type": "input_image", "image_url": image_url}]}},
    ]


def test_answer_tool_creates_a_function_call_output_and_asks_for_a_reply() -> None:
    backend, socket, _ = _opened()

    backend.answer_tool("call-1", "done")

    assert socket.sent == [
        {"type": "conversation.item.create",
         "item": {"type": "function_call_output", "call_id": "call-1", "output": "done"}},
        {"type": "response.create"},
    ]


def test_cancel_response_sends_a_cancel() -> None:
    backend, socket, _ = _opened()

    backend.cancel_response()

    assert socket.sent == [{"type": "response.cancel"}]


def test_cancel_response_after_close_does_nothing() -> None:
    backend, socket, _ = _opened()
    backend.close()
    socket.sent.clear()

    backend.cancel_response()

    assert socket.sent == []


def test_close_is_idempotent_and_rejects_later_sends() -> None:
    backend, socket, _ = _opened()

    backend.close()
    backend.close()

    assert socket.closed == 1
    assert backend.poll(0.0) == []
    with pytest.raises(RealtimeError):
        backend.send_text("hola")


def test_poll_maps_speech_transcription_and_turn_end() -> None:
    backend, socket, _ = _opened()
    socket.pending.append(_event("input_audio_buffer.speech_started"))
    socket.pending.append(_event("conversation.item.input_audio_transcription.completed", transcript="hola"))
    socket.pending.append(_event("response.audio_transcript.done", transcript="listo"))
    socket.pending.append(_event("response.done", response={"status": "completed"}))

    events = backend.poll(0.0)

    assert events == [
        RealtimeEvent(EventKind.SPEECH_STARTED),
        RealtimeEvent(EventKind.HEARD, text="hola"),
        RealtimeEvent(EventKind.SAID, text="listo"),
        RealtimeEvent(EventKind.TURN_DONE),
    ]


@pytest.mark.parametrize("name", ["response.audio.delta", "response.output_audio.delta"])
def test_poll_accepts_every_audio_delta_alias(name: str) -> None:
    backend, socket, _ = _opened()
    socket.pending.append(_event(name, delta=base64.b64encode(b"\x00\x01").decode()))

    events = backend.poll(0.0)

    assert events == [RealtimeEvent(EventKind.AUDIO, audio=b"\x00\x01")]


def test_poll_reports_a_tool_call_with_strictly_parsed_arguments() -> None:
    backend, socket, _ = _opened()
    arguments = json.dumps({"line": "open_app Safari"})
    socket.pending.append(_event("response.function_call_arguments.done", call_id="call-1",
                                 name="do", arguments=arguments))

    events = backend.poll(0.0)

    assert events == [RealtimeEvent(EventKind.TOOL_CALL, call_id="call-1", tool="do",
                                    arguments={"line": "open_app Safari"})]


def test_malformed_tool_arguments_fail_closed() -> None:
    backend, socket, _ = _opened()
    socket.pending.append(_event("response.function_call_arguments.done", call_id="call-1",
                                 name="do", arguments="not json"))

    events = backend.poll(0.0)

    assert events == [RealtimeEvent(EventKind.FAILED, text=MALFORMED_CALL_MESSAGE)]


def test_poll_reports_a_failed_event_for_malformed_json() -> None:
    backend, socket, _ = _opened()
    socket.pending.append("{not json")

    events = backend.poll(0.0)

    assert events == [RealtimeEvent(EventKind.FAILED, text=MALFORMED_EVENT_MESSAGE)]


def test_poll_ignores_unknown_event_types() -> None:
    backend, socket, _ = _opened()
    socket.pending.append(_event("response.something.new"))
    socket.pending.append(_event("input_audio_buffer.speech_started"))

    events = backend.poll(0.0)

    assert events == [RealtimeEvent(EventKind.SPEECH_STARTED)]


def test_a_server_error_becomes_a_failed_event() -> None:
    backend, socket, _ = _opened()
    socket.pending.append(_event("error", error={"message": "bad request"}))

    events = backend.poll(0.0)

    assert events == [RealtimeEvent(EventKind.FAILED, text="bad request")]


def test_a_no_active_cancel_error_is_ignored() -> None:
    backend, socket, _ = _opened()
    socket.pending.append(_event("error", error={
        "type": "invalid_request_error", "code": "response_cancel_not_active",
        "message": "Cancellation failed: no active response found",
    }))

    assert backend.poll(0.0) == []


def test_a_no_active_cancel_error_without_a_code_is_ignored() -> None:
    backend, socket, _ = _opened()
    socket.pending.append(_event("error", error={
        "type": "invalid_request_error",
        "message": "Cancellation failed: no active response found",
    }))

    assert backend.poll(0.0) == []


def test_a_different_server_error_after_cancel_is_still_failed() -> None:
    backend, socket, _ = _opened()
    socket.pending.append(_event("error", error={
        "type": "invalid_request_error",
        "code": "invalid_value",
        "message": "bad request",
    }))

    assert backend.poll(0.0) == [RealtimeEvent(EventKind.FAILED, text="bad request")]


def test_a_new_server_response_after_cancellation_can_answer_a_tool() -> None:
    backend, socket, _ = _opened()
    socket.pending.append(_event("response.created"))
    backend.poll(0.0)
    backend.cancel_response()
    socket.pending.append(_event("response.done", response={"status": "completed"}))
    backend.poll(0.0)
    socket.pending.append(_event("response.created"))
    backend.poll(0.0)
    backend.answer_tool("call-1", "done")
    socket.pending.append(_event("response.done", response={"status": "completed"}))
    backend.poll(0.0)

    assert socket.sent == [
        {"type": "response.cancel"},
        {"type": "conversation.item.create",
         "item": {"type": "function_call_output", "call_id": "call-1", "output": "done"}},
        {"type": "response.create"},
    ]


def test_a_broken_socket_reports_closed_once() -> None:
    backend, socket, _ = _opened()
    socket.is_broken = True

    assert backend.poll(0.0) == [RealtimeEvent(EventKind.CLOSED)]
    assert backend.poll(0.0) == []
