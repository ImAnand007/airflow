import pytest

from runtime.realtime import settings
from runtime.realtime.agent import LiveAgent
from runtime.realtime.runner import SessionTap
from tests.realtime.scene import Scene
from tests.support.openai_session import FakeSocket, _event, _opened


def _session(scene: Scene) -> tuple[LiveAgent, FakeSocket, SessionTap]:
    backend, socket, _ = _opened()
    tap = SessionTap(backend, lambda name, data: None, "en")
    socket.pending.append(_event("response.function_call_arguments.done", call_id="first",
                                 name="act", arguments='{"lines":["press #1"]}'))
    return LiveAgent(tap, scene.deps()), socket, tap


@pytest.mark.parametrize("threaded", [False, True])
def test_tool_and_new_picture_share_one_response_through_session_tap(threaded: bool) -> None:
    scene = Scene()
    agent, socket, tap = _session(scene)
    if threaded:
        tap.enable_outbox()
        agent.enable_worker()
    agent.step(0.0)
    assert agent.wait_for_worker(1.0)
    agent.close_worker(cancel=False, timeout_in_seconds=1.0)
    tap.close(drain=True)

    assert len(scene.executor.actions) == 1
    assert [event["type"] for event in socket.sent] == [
        "conversation.item.create", "conversation.item.create", "response.create",
    ]
    assert [event["item"]["type"] for event in socket.sent[:-1]] == ["function_call_output", "message"]


@pytest.mark.parametrize("threaded", [False, True])
def test_stop_in_the_same_poll_replies_once_without_restarting_speech(threaded: bool) -> None:
    scene = Scene()
    agent, socket, tap = _session(scene)
    if threaded:
        tap.enable_outbox()
        agent.enable_worker()
    socket.pending.append(_event("conversation.item.input_audio_transcription.completed", transcript="stop it"))
    agent.step(0.0)
    assert agent.wait_for_worker(1.0)
    agent.close_worker(cancel=False, timeout_in_seconds=1.0)
    tap.close(drain=True)

    assert scene.stop.is_set()
    assert scene.executor.actions == []
    assert "response.create" not in [event["type"] for event in socket.sent]
    assert [event["item"] for event in socket.sent if "item" in event] == [
        {"type": "function_call_output", "call_id": "first", "output": settings.result("interrupted")},
    ]
