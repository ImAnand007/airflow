from __future__ import annotations

from runtime.realtime.enums import EventKind
from runtime.realtime.schema import RealtimeEvent
from tests.realtime.scene import Scene


def tool_call(tool: str, arguments: dict, call_id: str = "c1") -> RealtimeEvent:
    return RealtimeEvent(kind=EventKind.TOOL_CALL, call_id=call_id, tool=tool, arguments=arguments)


def test_act_runs_the_lines_through_the_injected_run() -> None:
    scene = Scene([tool_call("act", {"lines": ['press @"search field"']})])

    scene.agent().step(0.0)

    assert [action.line() for action in scene.executor.actions] == ["press #1"]
    assert scene.backend.answers == [("c1", "done")]


def test_find_returns_a_reference_that_act_uses() -> None:
    scene = Scene([tool_call("find", {"target": "search field"}, "c1"),
                   tool_call("act", {"lines": ["press @t1"]}, "c2")])

    scene.agent().step(0.0)

    assert scene.backend.answers == [("c1", "t1"), ("c2", "done")]
    assert [action.line() for action in scene.executor.actions] == ["press #1"]


def test_a_reference_expires_after_an_action_changes_the_screen() -> None:
    scene = Scene([tool_call("find", {"target": "search field"}, "c1"),
                   tool_call("act", {"lines": ["press #1"]}, "c2"),
                   tool_call("act", {"lines": ["press @t1"]}, "c3")])

    scene.agent().step(0.0)

    assert [action.line() for action in scene.executor.actions] == ["press #1"]
    assert scene.backend.answers[-1] == ("c3", "failed")


def test_check_returns_the_judges_answer() -> None:
    scene = Scene([tool_call("check", {"question": "Is the field empty?"})])

    scene.agent().step(0.0)

    assert scene.backend.answers == [("c1", "yes")]
    assert scene.judge.asked[0].instructions == "Is the field empty?"


def test_a_no_from_the_judge_is_reported() -> None:
    scene = Scene([tool_call("check", {"question": "Is the field empty?"})])
    scene.judge.probability = 0.1

    scene.agent().step(0.0)

    assert scene.backend.answers == [("c1", "no")]


def test_say_shows_text_and_mark_draws() -> None:
    scene = Scene([tool_call("say", {"text": "Looking"}, "c1"),
                   tool_call("mark", {"lines": ["draw circle #4"]}, "c2")])

    scene.agent().step(0.0)

    assert scene.shown == ["Looking"]
    assert scene.marked == [["draw circle #4"]]
    assert scene.backend.answers == [("c1", "done"), ("c2", "done")]


def test_task_delegates_reports_its_status_and_stops() -> None:
    scene = Scene([tool_call("task", {"operation": "delegate", "text": "book a table"}, "c1"),
                   tool_call("task", {"operation": "status"}, "c2"),
                   tool_call("task", {"operation": "stop"}, "c3")])

    scene.agent().step(0.0)

    assert scene.task.started == ["book a table"]
    assert scene.task.stopped == 1
    assert scene.backend.answers == [("c1", "working"), ("c2", "done: the table is booked"),
                                     ("c3", "stopped")]


def test_task_delegate_is_refused_in_guide_mode() -> None:
    scene = Scene([tool_call("task", {"operation": "delegate", "text": "book a table"})])
    scene.guided = True

    scene.agent().step(0.0)

    assert scene.task.started == []
    assert scene.backend.answers == [("c1", "failed")]


def test_task_delegate_with_empty_text_is_refused() -> None:
    scene = Scene([tool_call("task", {"operation": "delegate", "text": ""})])

    scene.agent().step(0.0)

    assert scene.task.started == []
    assert scene.backend.answers == [("c1", "failed")]


def test_task_delegate_with_missing_text_is_refused() -> None:
    scene = Scene([tool_call("task", {"operation": "delegate"})])

    scene.agent().step(0.0)

    assert scene.task.started == []
    assert scene.backend.answers == [("c1", "failed")]


def test_task_delegate_with_non_string_text_is_refused() -> None:
    scene = Scene([tool_call("task", {"operation": "delegate", "text": 42})])

    scene.agent().step(0.0)

    assert scene.task.started == []
    assert scene.backend.answers == [("c1", "failed")]


def test_stopping_a_task_does_not_end_the_conversation() -> None:
    scene = Scene([tool_call("task", {"operation": "stop"})])

    scene.agent().step(0.0)

    assert scene.backend.answers == [("c1", "stopped")]
    assert not scene.stop.is_set()


def test_speech_without_a_reply_does_not_stop_the_delegated_task() -> None:
    scene = Scene([RealtimeEvent(kind=EventKind.SPEECH_STARTED)])
    agent = scene.agent()

    agent.step(0.0)

    assert scene.task.stopped == 0


def test_interrupting_stops_the_delegated_task() -> None:
    scene = Scene([])
    agent = scene.agent()

    agent.interrupt()

    assert scene.task.stopped == 1


def test_speech_started_without_a_reply_does_not_interrupt() -> None:
    scene = Scene([RealtimeEvent(kind=EventKind.SPEECH_STARTED)])

    scene.agent().step(0.0)

    assert scene.backend.cancelled == 0
    assert scene.audio.stopped == 0
    assert not scene.stop.is_set()


def test_a_stop_phrase_heard_cancels_the_reply() -> None:
    scene = Scene([RealtimeEvent(kind=EventKind.HEARD, text="stop it")])

    scene.agent().step(0.0)

    assert scene.backend.cancelled == 1
    assert scene.stop.is_set()


def test_ordinary_speech_does_not_cancel_the_reply() -> None:
    scene = Scene([RealtimeEvent(kind=EventKind.HEARD, text="what time is it")])

    scene.agent().step(0.0)

    assert scene.backend.cancelled == 0
    assert not scene.stop.is_set()


def test_talking_over_stops_the_action_in_progress() -> None:
    scene = Scene([tool_call("act", {"lines": ["press #1", "press #2"]})])
    scene.executor.on_run = scene.stop.set

    scene.agent().step(0.0)

    assert [action.line() for action in scene.executor.actions] == ["press #1"]
    assert scene.backend.answers == [("c1", "interrupted")]


def test_talking_over_answers_the_pending_tool_call_as_interrupted() -> None:
    scene = Scene([tool_call("act", {"lines": ["press #1", "press #2"]})])
    agent = scene.agent()
    scene.executor.on_run = agent.interrupt

    agent.step(0.0)

    assert scene.backend.answers == [("c1", "interrupted")]
    assert scene.stop.is_set()


def test_a_picture_is_sent_after_an_action_changes_the_screen() -> None:
    scene = Scene([tool_call("act", {"lines": ["press #1"]})])

    scene.agent().step(0.0)

    assert scene.backend.pictures == [b"picture"]


def test_a_window_that_changes_by_itself_is_sent() -> None:
    scene = Scene([])

    scene.agent().step(0.0)

    assert scene.backend.pictures == [b"picture"]
    assert scene.captures == 1


def test_an_idle_conversation_captures_at_most_once_per_second() -> None:
    scene = Scene([])
    agent = scene.agent()

    agent.step(0.0)
    agent.step(0.0)

    assert scene.captures == 1
    assert scene.backend.pictures == [b"picture"]


def test_the_same_picture_is_not_sent_twice() -> None:
    scene = Scene([tool_call("act", {"lines": ["press #1"]}, "c1")])
    agent = scene.agent()

    agent.step(0.0)
    scene.backend.queue([tool_call("act", {"lines": ["press #1"]}, "c2")])
    agent.step(0.0)

    assert scene.backend.pictures == [b"picture"]


def test_a_picture_is_not_taken_while_the_rate_holds() -> None:
    scene = Scene([RealtimeEvent(kind=EventKind.HEARD, text="hello")])
    agent = scene.agent()

    agent.step(0.0)
    scene.backend.queue([RealtimeEvent(kind=EventKind.HEARD, text="hello again")])
    agent.step(0.0)

    assert scene.backend.pictures == [b"picture"]
    assert scene.captures == 1


def test_audio_from_the_backend_is_played() -> None:
    scene = Scene([RealtimeEvent(kind=EventKind.AUDIO, audio=b"pcm")])

    scene.agent().step(0.0)

    assert scene.audio.played == [(b"pcm", 24000)]
