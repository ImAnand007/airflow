from __future__ import annotations

from tests.support.openai_session import FakeSocket, _event, _opened

PICTURE = b"\xff\xd8"
ITEM = "conversation.item.create"
REPLY = "response.create"


def _types(socket: FakeSocket) -> list[object]:
    return [event["type"] for event in socket.sent]


def test_a_screen_that_keeps_changing_never_asks_the_model_to_speak() -> None:
    backend, socket, _ = _opened()

    for _ in range(3):
        backend.begin_turn()
        backend.send_picture(PICTURE)
        backend.flush_turn()
        backend.poll(0.0)

    assert _types(socket) == [ITEM, ITEM, ITEM]


def test_a_picture_sent_during_a_reply_does_not_ask_for_another_one() -> None:
    backend, socket, _ = _opened()
    socket.pending.append(_event("response.created"))
    backend.poll(0.0)

    backend.send_picture(PICTURE)
    socket.pending.append(_event("response.done", response={"status": "completed"}))
    backend.poll(0.0)

    assert _types(socket) == [ITEM]


def test_a_picture_keeps_the_reply_a_tool_answer_is_waiting_for() -> None:
    backend, socket, _ = _opened()
    socket.pending.append(_event("response.created"))
    backend.poll(0.0)

    backend.answer_tool("call-1", "done")
    backend.send_picture(PICTURE)
    assert _types(socket) == [ITEM, ITEM]
    socket.pending.append(_event("response.done", response={"status": "completed"}))
    backend.poll(0.0)

    assert _types(socket) == [ITEM, ITEM, REPLY]


def test_text_after_a_picture_still_asks_for_one_reply() -> None:
    backend, socket, _ = _opened()

    backend.send_picture(PICTURE)
    backend.send_text("hola")

    assert _types(socket) == [ITEM, ITEM, REPLY]


def test_a_picture_after_a_cancelled_reply_does_not_restart_it() -> None:
    backend, socket, _ = _opened()
    backend.cancel_response()

    backend.send_picture(PICTURE)

    assert _types(socket) == ["response.cancel", ITEM]
