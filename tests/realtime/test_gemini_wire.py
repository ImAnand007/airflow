from __future__ import annotations

import base64

import pytest

from runtime.realtime import geminiwire as wire


def test_create_names_the_model_instructions_tools_language_and_audio():
    payload = wire.encode_create(
        "gemini-live-1", "planner instructions",
        [wire.tool_declaration("act", "do it", {"type": "object"})], "es", True)

    assert payload["event_type"] == "interaction.create"
    assert payload["model"] == "gemini-live-1"
    assert payload["store"] is False
    assert payload["system_instruction"] == "planner instructions"
    assert payload["tools"] == [{
        "type": "function", "name": "act", "description": "do it", "parameters": {"type": "object"},
    }]
    generation = payload["generation_config"]
    assert generation["audio_config"] == {"input_stream": "audio/pcm;rate=16000"}
    assert generation["speech_config"] == [{"language": "es"}]
    assert generation["response_modalities"] == ["audio"]


def test_a_text_only_session_drops_speech_and_asks_for_text():
    payload = wire.encode_create("gemini-live-1", "", [], "", False)

    generation = payload["generation_config"]
    assert generation["response_modalities"] == ["text"]
    assert "speech_config" not in generation


def test_audio_frame_carries_base64_pcm():
    payload = wire.encode_audio(b"\x01\x02\x03")

    assert payload == {
        "event_type": "input.audio.append",
        "data": base64.b64encode(b"\x01\x02\x03").decode("ascii"),
    }


def test_picture_frame_carries_the_jpeg_mime():
    payload = wire.encode_picture(b"\xff\xd8\xff")

    assert payload["event_type"] == "input.video.append"
    assert payload["mime_type"] == "image/jpeg"
    assert payload["data"] == base64.b64encode(b"\xff\xd8\xff").decode("ascii")


def test_text_turn_is_a_single_content_part():
    assert wire.encode_text("open notes") == {
        "event_type": "input",
        "content": [{"type": "text", "text": "open notes"}],
    }


def test_function_result_names_the_call_and_is_not_an_error():
    assert wire.encode_function_result("call-1", "act", "done") == {
        "event_type": "function_result", "call_id": "call-1", "name": "act",
        "is_error": False, "result": "done",
    }


def test_cancel_frame_is_bare():
    assert wire.encode_cancel() == {"event_type": "interaction.cancel"}


def test_parse_event_returns_a_json_object():
    assert wire.parse_event('{"event_type": "x"}') == {"event_type": "x"}


@pytest.mark.parametrize("raw", ["not json", "[]", 5, None])
def test_parse_event_rejects_anything_that_is_not_a_json_object(raw: str | int | None):
    with pytest.raises(wire.WireError):
        wire.parse_event(raw)


@pytest.mark.parametrize("event", [{}, {"event_type": ""}, {"event_type": 1}, {"event_type": []}])
def test_event_type_requires_a_non_empty_string(event: dict):
    with pytest.raises(wire.WireError):
        wire.event_type(event)


def test_audio_bytes_round_trips_and_rejects_malformed_base64():
    payload = wire.encode_audio(b"pcm-data")

    assert wire.audio_bytes(payload) == b"pcm-data"
    for malformed in [{"data": "not base64!"}, {"data": ""}, {}, {"data": 5}]:
        with pytest.raises(wire.WireError):
            wire.audio_bytes(malformed)


def test_transcript_helpers_read_text_source_and_interim():
    delta = {"event_type": "output.transcript.delta", "source": "user", "text": "abrí"}

    assert wire.transcript_text(delta) == "abrí"
    assert wire.source(delta) == "user"
    assert wire.transcription_is_interim(delta) is False
    assert wire.transcript_text({}) == ""
    assert wire.transcription_is_interim({"transcription_type": "interim"}) is True


def test_call_helpers_return_the_ids_and_empty_arguments():
    call = {"event_type": "function_call", "call_id": "c1", "name": "act"}

    assert wire.call_id(call) == "c1"
    assert wire.tool_name(call) == "act"
    assert wire.arguments(call) == {}
    assert wire.arguments({**call, "arguments": {"x": 1}}) == {"x": 1}


@pytest.mark.parametrize("event", [
    {"name": "act"}, {"call_id": "", "name": "act"}, {"call_id": 1, "name": "act"},
])
def test_call_id_must_be_a_non_empty_string(event: dict):
    with pytest.raises(wire.WireError):
        wire.call_id(event)


@pytest.mark.parametrize("event", [{"call_id": "c1"}, {"call_id": "c1", "name": ""}])
def test_tool_name_must_be_a_non_empty_string(event: dict):
    with pytest.raises(wire.WireError):
        wire.tool_name(event)


def test_arguments_must_be_a_mapping_when_present():
    with pytest.raises(wire.WireError):
        wire.arguments({"arguments": "nope"})


def test_status_requires_a_string():
    assert wire.status({"status": "idle"}) == "idle"
    with pytest.raises(wire.WireError):
        wire.status({})
