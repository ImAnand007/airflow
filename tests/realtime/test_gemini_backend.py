from __future__ import annotations

import base64

import pytest

from runtime.realtime.enums import EventKind
from runtime.realtime.gemini import GeminiLive, configured_model
from runtime.realtime.schema import RealtimeBackend, RealtimeError
from tests.realtime.test_gemini_fakes import (
    MODEL, FakeConnector, frame, kinds, make_setup, open_backend,
)


def test_the_backend_satisfies_the_realtime_contract():
    live = GeminiLive(FakeConnector(), "key", MODEL)

    assert isinstance(live, RealtimeBackend)
    assert live.name == "gemini"
    assert live.input_rate == 16_000 and live.output_rate == 24_000


def test_open_sends_one_session_setup_and_is_idempotent():
    connector = FakeConnector()
    live = GeminiLive(connector, "key", MODEL)

    live.open(make_setup())
    live.open(make_setup())

    assert connector.keys == ["key"]
    assert len(connector.socket.frames) == 1
    create = connector.socket.frames[0]
    assert create["event_type"] == "interaction.create"
    assert create["model"] == MODEL
    assert create["store"] is False
    assert create["system_instruction"] == "planner instructions"
    assert create["tools"] == [{
        "type": "function", "name": "act", "description": "do it", "parameters": {"type": "object"},
    }]
    assert create["generation_config"]["speech_config"] == [{"language": "es"}]


def test_the_configured_default_model_is_used_when_none_is_given():
    connector = FakeConnector()
    live = GeminiLive(connector, "key", None)

    live.open(make_setup())

    assert connector.socket.frames[0]["model"] == configured_model() == "gemini-live-1"


def test_sending_input_frames_round_trips_the_payloads():
    connector = FakeConnector()
    live = open_backend(connector)

    live.send_audio(b"\x01\x02")
    live.send_picture(b"\xff\xd8")
    live.send_text("hello")

    audio, picture, text = connector.socket.frames[-3:]
    assert audio == {"event_type": "input.audio.append", "data": "AQI="}
    assert picture["event_type"] == "input.video.append" and picture["data"] == "/9g="
    assert text == {"event_type": "input", "content": [{"type": "text", "text": "hello"}]}


def test_a_scripted_conversation_produces_events_in_order():
    connector = FakeConnector([
        frame("output.transcript.start", source="user"),
        frame("output.transcript.delta", source="user", text="abrí", transcription_type="final"),
        frame("output.transcript.delta", source="model", text="ok", transcription_type="final"),
        frame("output.audio.append", data=base64.b64encode(b"pcm").decode("ascii")),
        frame("function_call", call_id="call-1", name="act", arguments={"x": 1}),
        frame("interaction.status_update", status="idle"),
    ])
    live = open_backend(connector)

    events = live.poll(0.5)

    assert kinds(events) == [
        EventKind.SPEECH_STARTED, EventKind.HEARD, EventKind.SAID, EventKind.AUDIO,
        EventKind.TOOL_CALL, EventKind.TURN_DONE,
    ]
    assert events[1].text == "abrí" and events[2].text == "ok"
    assert events[3].audio == b"pcm"
    assert events[4].call_id == "call-1" and events[4].tool == "act" and events[4].arguments == {"x": 1}


def test_a_barge_in_reports_speech_started():
    live = open_backend(FakeConnector([frame("output.interrupted")]))

    assert kinds(live.poll(0.0)) == [EventKind.SPEECH_STARTED]


@pytest.mark.parametrize("ignored", [
    frame("output.transcript.delta", source="user", text="ab", transcription_type="interim"),
    frame("output.transcript.delta", source="user", text=""),
    frame("output.transcript.delta", source="narrator", text="hi"),
    frame("output.transcript.start", source="model"),
])
def test_uncommitted_or_foreign_transcripts_produce_nothing(ignored: str):
    assert open_backend(FakeConnector([ignored])).poll(0.0) == []


@pytest.mark.parametrize("ignored", [
    frame("interaction.created"), frame("interaction.connected"),
    frame("output.audio.start", stream_id="s"), frame("output.audio.stop", stream_id="s"),
    frame("output.transcript.stop", transcript_id="t"),
    frame("interaction.status_update", status="in_progress"),
    frame("interaction.status_update", status="requires_action"),
    frame("step.start"), frame("step.delta"), frame("step.stop"), frame("usage_update"),
    frame("media.active"), frame("media.standby"),
])
def test_documented_benign_events_produce_nothing(ignored: str):
    assert open_backend(FakeConnector([ignored])).poll(0.0) == []


def test_answer_tool_returns_the_result_under_the_pending_name():
    connector = FakeConnector([frame("function_call", call_id="call-1", name="act", arguments={})])
    live = open_backend(connector)
    assert kinds(live.poll(0.0)) == [EventKind.TOOL_CALL]

    live.answer_tool("call-1", "done")

    assert connector.socket.frames[-1] == {
        "event_type": "function_result", "call_id": "call-1", "name": "act",
        "is_error": False, "result": "done",
    }


def test_answering_an_unknown_tool_call_fails_closed():
    with pytest.raises(RealtimeError):
        open_backend(FakeConnector()).answer_tool("missing", "done")


def test_cancel_response_sends_no_wire_frame():
    connector = FakeConnector()
    live = open_backend(connector)

    assert live.cancel_response() is None
    assert len(connector.socket.frames) == 1
