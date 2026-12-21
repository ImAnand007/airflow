from __future__ import annotations

import base64

import pytest

from runtime.realtime.enums import EventKind
from runtime.realtime.openai import OpenAIRealtime
from runtime.realtime.schema import RealtimeError, RealtimeEvent
from tests.support.openai_session import FakeSocket, _event, _opened

PICTURE = b"\xff\xd8"
IMAGE_URL = "data:image/jpeg;base64," + base64.b64encode(PICTURE).decode()
RESPONSE_CREATE = {"type": "response.create"}
RESPONSE_CANCEL = {"type": "response.cancel"}


def _item(item: dict[str, object]) -> dict[str, object]:
    return {"type": "conversation.item.create", "item": item}


def _tool_output(call_id: str, output: str) -> dict[str, object]:
    return _item({"type": "function_call_output", "call_id": call_id, "output": output})


def _message(part: dict[str, object]) -> dict[str, object]:
    return _item({"type": "message", "role": "user", "content": [part]})


def _picture_item(image_url: str = IMAGE_URL) -> dict[str, object]:
    return _message({"type": "input_image", "image_url": image_url})


def _types(socket: FakeSocket) -> list[object]:
    return [event.get("type") for event in socket.sent]


def test_an_open_turn_coalesces_tool_replies_and_a_picture_into_one_response() -> None:
    backend, socket, _ = _opened()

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
    backend, socket, _ = _opened()

    backend.begin_turn()
    backend.flush_turn()
    backend.flush_turn()

    assert socket.sent == []


def test_flushing_a_turn_twice_creates_only_one_response() -> None:
    backend, socket, _ = _opened()

    backend.begin_turn()
    backend.answer_tool("call-1", "done")
    backend.flush_turn()
    backend.flush_turn()

    assert _types(socket) == ["conversation.item.create", "response.create"]


def test_an_empty_picture_in_an_open_turn_does_not_request_a_response() -> None:
    backend, socket, _ = _opened()

    backend.begin_turn()
    backend.send_picture(b"")
    backend.flush_turn()

    assert socket.sent == []


def test_a_malformed_tool_reply_in_an_open_turn_does_not_request_a_response() -> None:
    backend, socket, _ = _opened()

    backend.begin_turn()
    with pytest.raises(RealtimeError):
        backend.answer_tool("", "done")
    backend.flush_turn()

    assert socket.sent == []


def test_send_text_inside_an_open_turn_is_coalesced_into_one_response() -> None:
    backend, socket, _ = _opened()

    backend.begin_turn()
    backend.send_text("hola")
    backend.flush_turn()

    assert socket.sent == [
        _message({"type": "input_text", "text": "hola"}),
        RESPONSE_CREATE,
    ]


def test_an_interrupted_turn_keeps_tool_replies_without_retriggering_speech() -> None:
    backend, socket, _ = _opened()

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
    backend, socket, _ = _opened()

    backend.begin_turn()
    backend.answer_tool("call-1", "done")
    backend.flush_turn()
    socket.pending.append(_event("response.created"))
    backend.poll(0.0)
    socket.pending.append(_event("response.done", response={"status": "completed"}))
    backend.poll(0.0)
    backend.begin_turn()
    backend.send_picture(PICTURE)
    backend.flush_turn()

    assert socket.sent == [
        _tool_output("call-1", "done"),
        RESPONSE_CREATE,
        _picture_item(),
        RESPONSE_CREATE,
    ]


def test_a_socket_error_while_answering_a_tool_fails_closed_without_a_response() -> None:
    backend, socket, _ = _opened()
    backend.begin_turn()
    socket.is_broken = True

    with pytest.raises(RealtimeError):
        backend.answer_tool("call-1", "done")
    backend.flush_turn()

    assert socket.sent == []
    with pytest.raises(RealtimeError):
        backend.answer_tool("call-2", "done")


def test_a_socket_error_while_creating_a_response_fails_closed_without_a_retry() -> None:
    backend, socket, _ = _opened()
    backend.begin_turn()
    backend.answer_tool("call-1", "done")
    socket.is_broken = True

    with pytest.raises(RealtimeError):
        backend.flush_turn()
    backend.flush_turn()

    assert _types(socket) == ["conversation.item.create"]


def test_a_picture_is_never_replayed_into_a_later_turn() -> None:
    backend, socket, _ = _opened()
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
        _tool_output("call-1", "interrupted"),
    ]


def test_a_server_response_defers_continuation_until_response_done_across_polls() -> None:
    backend, socket, _ = _opened()
    socket.pending.append(_event("response.created"))
    assert backend.poll(0.0) == []

    backend.answer_tool("call-1", "first")
    backend.answer_tool("call-2", "second")
    assert _types(socket) == ["conversation.item.create", "conversation.item.create"]

    socket.pending.append(_event("response.done", response={"status": "completed"}))
    assert backend.poll(0.0) == [RealtimeEvent(EventKind.TURN_DONE)]
    assert socket.sent[-1] == RESPONSE_CREATE
    assert _types(socket).count("response.create") == 1


def test_a_local_response_request_defers_continuation_until_created_and_done() -> None:
    backend, socket, _ = _opened()
    backend.answer_tool("call-1", "first")
    backend.answer_tool("call-2", "second")
    assert _types(socket) == ["conversation.item.create", "response.create",
                              "conversation.item.create"]

    socket.pending.append(_event("response.created"))
    backend.poll(0.0)
    assert _types(socket).count("response.create") == 1

    socket.pending.append(_event("response.done", response={"status": "completed"}))
    backend.poll(0.0)
    assert _types(socket) == ["conversation.item.create", "response.create",
                              "conversation.item.create", "response.create"]


def test_cancelling_an_active_response_drops_its_deferred_continuation() -> None:
    backend, socket, _ = _opened()
    socket.pending.append(_event("response.created"))
    backend.poll(0.0)
    backend.send_picture(PICTURE)
    backend.cancel_response()

    assert socket.sent == [_picture_item(), RESPONSE_CANCEL]

    socket.pending.append(_event("response.done", response={"status": "completed"}))
    backend.poll(0.0)
    backend.answer_tool("call-1", "interrupted")
    assert _types(socket) == ["conversation.item.create", "response.cancel",
                              "conversation.item.create"]
    assert "response.create" not in _types(socket)


def test_cancelling_a_local_request_sends_cancel_and_suppresses_continuation() -> None:
    backend, socket, _ = _opened()
    backend.answer_tool("call-1", "done")
    backend.answer_tool("call-2", "done")
    backend.cancel_response()

    assert _types(socket) == ["conversation.item.create", "response.create",
                              "conversation.item.create", "response.cancel"]

    socket.pending.append(_event("response.done", response={"status": "completed"}))
    backend.poll(0.0)
    assert _types(socket).count("response.create") == 1


def test_a_new_user_turn_after_cancelling_in_idle_can_request_a_response() -> None:
    backend, socket, _ = _opened()
    backend.cancel_response()

    backend.send_text("hola")

    assert socket.sent[-2:] == [_message({"type": "input_text", "text": "hola"}), RESPONSE_CREATE]


def test_closing_during_an_active_response_clears_the_deferred_continuation() -> None:
    backend, socket, _ = _opened()
    socket.pending.append(_event("response.created"))
    backend.poll(0.0)
    backend.answer_tool("call-1", "done")
    backend.close()
    socket.sent.clear()

    socket.pending.append(_event("response.done", response={"status": "completed"}))
    assert backend.poll(0.0) == []
    assert socket.sent == []


def test_a_socket_error_while_polling_drops_a_deferred_continuation() -> None:
    backend, socket, _ = _opened()
    socket.pending.append(_event("response.created"))
    backend.poll(0.0)
    backend.answer_tool("call-1", "done")
    socket.is_broken = True

    assert backend.poll(0.0) == [RealtimeEvent(EventKind.CLOSED)]
    assert _types(socket) == ["conversation.item.create"]
