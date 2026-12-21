from __future__ import annotations

from runtime.realtime.agent import LiveAgent
from runtime.realtime.enums import EventKind
from runtime.realtime.fake import FakeBackend
from runtime.realtime.runner import SessionTap
from runtime.realtime.schema import RealtimeEvent
from tests.realtime.scene import Scene
from tests.realtime.test_agent import tool_call


class TurnBackend(FakeBackend):
    def __init__(self, events=()) -> None:
        super().__init__(events)
        self.turns: list[str] = []

    def begin_turn(self) -> None:
        self.turns.append("begin")

    def flush_turn(self) -> None:
        self.turns.append("flush")


def test_step_opens_a_turn_then_flushes_after_the_answer_and_picture() -> None:
    backend = TurnBackend([tool_call("act", {"lines": ["press #1"]}, "c1")])
    scene = Scene()
    scene.backend = backend
    events: list[str] = []
    original_answer = backend.answer_tool
    original_picture = backend.send_picture

    def answer(call_id: str, result: str) -> None:
        events.append("answer")
        original_answer(call_id, result)

    def picture(jpeg: bytes) -> None:
        events.append("picture")
        original_picture(jpeg)

    backend.answer_tool = answer
    backend.send_picture = picture

    LiveAgent(backend, scene.deps()).step(0.0)

    assert backend.turns == ["begin", "flush"]
    assert events == ["answer", "picture"]


def test_session_tap_forwards_turn_boundaries_only_when_the_backend_has_them() -> None:
    backend = TurnBackend()
    tap = SessionTap(backend, lambda kind, data: None, "en")

    tap.begin_turn()
    tap.flush_turn()

    plain = FakeBackend()
    plain_tap = SessionTap(plain, lambda kind, data: None, "en")
    plain_tap.begin_turn()
    plain_tap.flush_turn()

    assert backend.turns == ["begin", "flush"]


def test_a_terminal_poll_does_not_open_an_output_turn() -> None:
    backend = TurnBackend([RealtimeEvent(kind=EventKind.CLOSED)])
    scene = Scene()
    scene.backend = backend

    LiveAgent(backend, scene.deps()).step(0.0)

    assert backend.turns == []
