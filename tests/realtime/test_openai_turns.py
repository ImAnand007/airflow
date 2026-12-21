from __future__ import annotations

import base64

import pytest

from runtime.realtime.openai import OpenAIRealtime
from runtime.realtime.schema import RealtimeError, SessionSetup, ToolSpec
from tests.realtime.test_openai_backend import FakeSocket

MODEL = "gpt-realtime"
SETUP = SessionSetup(
    instructions="be brief",
    tools=(ToolSpec(name="do", description="do it", parameters={"type": "object"}),),
)
PICTURE = b"\xff\xd8"
IMAGE_URL = "data:image/jpeg;base64," + base64.b64encode(PICTURE).decode()
RESPONSE_CREATE = {"type": "response.create"}
RESPONSE_CANCEL = {"type": "response.cancel"}


def _opened() -> tuple[OpenAIRealtime, FakeSocket]:
    socket = FakeSocket()
    backend = OpenAIRealtime(lambda url, headers: socket, "test-key", MODEL)
    backend.open(SETUP)
    socket.sent.clear()
    return backend, socket


def _item(item: dict[str, object]) -> dict[str, object]:
    return {"type": "conversation.item.create", "item": item}


def _tool_output(call_id: str, output: str) -> dict[str, object]:
    return _item({"type": "function_call_output", "call_id": call_id, "output": output})


def _picture_item(image_url: str = IMAGE_URL) -> dict[str, object]:
    return _item({
        "type": "message",
        "role": "user",
        "content": {"type": "input_image", "image_url": image_url},
    })


def _types(socket: FakeSocket) -> list[object]:
    return [event.get("type") for event in socket.sent]


def test_an_open_turn_coalesces_tool_replies_and_a_picture_into_one_response() -> None:
    backend, socket = _opened()

    backend.begin_turn()
    backend.answer_tool("call-1", "first")
    backend.send_picture(PICTURE)
    backend.answer_tool("call-2", "second")

    assert socket.sent == [
        _tool_output("call-1", "first"),
        _picture_item(),
        _tool_output("call-2", "second"),
    ]

    backend.flush_turn()

    assert socket.sent == [
        _tool_output("call-1", "first"),
        _picture_item(),
        _tool_output("call-2", "second"),
        RESPONSE_CREATE,
    ]


def test_an_open_turn_with_no_items_sends_nothing_on_flush() -> None:
    backend, socket = _opened()

    backend.begin_turn()
    backend.flush_turn()
    backend.flush_turn()

    assert socket.sent == []


def test_flushing_a_turn_twice_creates_only_one_response() -> None:
    backend, socket = _opened()

    backend.begin_turn()
    backend.answer_tool("call-1", "done")
    backend.flush_turn()
    backend.flush_turn()

    assert _types(socket) == ["conversation.item.create", "response.create"]


def test_an_empty_picture_in_an_open_turn_does_not_request_a_response() -> None:
    backend, socket = _opened()

    backend.begin_turn()
    backend.send_picture(b"")
    backend.flush_turn()

    assert socket.sent == []


def test_a_malformed_tool_reply_in_an_open_turn_does_not_request_a_response() -> None:
    backend, socket = _opened()

    backend.begin_turn()
    with pytest.raises(RealtimeError):
        backend.answer_tool("", "done")
    backend.flush_turn()

    assert socket.sent == []


def test_send_text_inside_an_open_turn_is_coalesced_into_one_response() -> None:
    backend, socket = _opened()

    backend.begin_turn()
    backend.send_text("hola")
    backend.flush_turn()

    assert socket.sent == [
        _item({"type": "message", "role": "user",
               "content": {"type": "input_text", "text": "hola"}}),
        RESPONSE_CREATE,
    ]


def test_cancel_during_an_open_turn_is_sent_at_once() -> None:
    backend, socket = _opened()

    backend.begin_turn()
    backend.answer_tool("call-1", "done")
    backend.cancel_response()

    assert _types(socket) == [
        "conversation.item.create",
        "response.cancel",
    ]


def test_a_cancelled_turn_does_not_create_a_response_on_flush() -> None:
    backend, socket = _opened()

    backend.begin_turn()
    backend.answer_tool("call-1", "done")
    backend.cancel_response()
    backend.flush_turn()

    assert _types(socket).count("response.create") == 0


def test_an_interrupted_turn_keeps_tool_replies_without_retriggering_speech() -> None:
    backend, socket = _opened()

    backend.begin_turn()
    backend.answer_tool("call-1", "interrupted")
    backend.cancel_response()
    backend.answer_tool("call-2", "interrupted")
    backend.flush_turn()

    assert socket.sent == [
        _tool_output("call-1", "interrupted"),
        RESPONSE_CANCEL,
        _tool_output("call-2", "interrupted"),
    ]


def test_separate_normal_turns_each_get_one_response_after_their_items() -> None:
    backend, socket = _opened()

    backend.begin_turn()
    backend.answer_tool("call-1", "done")
    backend.flush_turn()
    backend.begin_turn()
    backend.send_picture(PICTURE)
    backend.flush_turn()

    assert socket.sent == [
        _tool_output("call-1", "done"),
        RESPONSE_CREATE,
        _picture_item(),
        RESPONSE_CREATE,
    ]


def test_a_cancelled_turn_does_not_block_the_next_normal_turn() -> None:
    backend, socket = _opened()

    backend.begin_turn()
    backend.answer_tool("call-1", "done")
    backend.cancel_response()
    backend.flush_turn()
    backend.begin_turn()
    backend.answer_tool("call-2", "done")
    backend.flush_turn()

    assert socket.sent[-2:] == [_tool_output("call-2", "done"), RESPONSE_CREATE]
    assert _types(socket).count("response.create") == 1


def test_a_closed_session_does_not_create_a_response_on_flush() -> None:
    backend, socket = _opened()
    backend.begin_turn()
    backend.answer_tool("call-1", "done")
    backend.close()
    socket.sent.clear()

    backend.flush_turn()

    assert socket.sent == []


def test_a_socket_error_while_answering_a_tool_fails_closed_without_a_response() -> None:
    backend, socket = _opened()
    backend.begin_turn()
    socket.is_broken = True

    with pytest.raises(RealtimeError):
        backend.answer_tool("call-1", "done")
    backend.flush_turn()

    assert socket.sent == []
    with pytest.raises(RealtimeError):
        backend.answer_tool("call-2", "done")


def test_a_socket_error_while_creating_a_response_fails_closed_without_a_retry() -> None:
    backend, socket = _opened()
    backend.begin_turn()
    backend.answer_tool("call-1", "done")
    socket.is_broken = True

    with pytest.raises(RealtimeError):
        backend.flush_turn()
    backend.flush_turn()

    assert _types(socket) == ["conversation.item.create"]


def test_a_picture_is_never_replayed_into_a_later_turn() -> None:
    backend, socket = _opened()
    backend.begin_turn()
    backend.send_picture(PICTURE)
    backend.cancel_response()
    backend.flush_turn()
    backend.begin_turn()
    backend.answer_tool("call-1", "done")
    backend.flush_turn()

    image_events = [event for event in socket.sent if event == _picture_item()]
    assert len(image_events) == 1
    assert socket.sent == [
        _picture_item(),
        RESPONSE_CANCEL,
        _tool_output("call-1", "done"),
        RESPONSE_CREATE,
    ]
