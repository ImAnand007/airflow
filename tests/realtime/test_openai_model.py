from __future__ import annotations

import pytest

from runtime.realtime.openai import EMPTY_MODEL_MESSAGE, OpenAIRealtime, _Settings, _settings
from runtime.realtime.schema import RealtimeError, SessionSetup
from tests.realtime.test_openai_backend import FakeSocket
from tests.support.openai_session import MODEL


SETUP = SessionSetup(instructions="be brief", tools=())
NO_MODEL = _Settings(model="", voice="alloy", transcription_model="", input_rate=24000, output_rate=24000)


def test_the_shipped_configuration_names_a_realtime_model() -> None:
    assert _settings().model == "gpt-realtime"


def test_open_refuses_with_a_clear_error_when_no_model_is_configured() -> None:
    backend = OpenAIRealtime(lambda url, headers: FakeSocket(), "test-key", "", settings=NO_MODEL)

    with pytest.raises(RealtimeError) as raised:
        backend.open(SETUP)

    assert str(raised.value) == EMPTY_MODEL_MESSAGE


def test_a_configuration_without_a_transcription_model_leaves_transcription_out() -> None:
    socket = FakeSocket()
    backend = OpenAIRealtime(lambda url, headers: socket, "test-key", MODEL, settings=NO_MODEL)

    backend.open(SETUP)

    session = socket.sent[0]["session"]
    assert session["audio"]["input"] == {
        "format": {"type": "audio/pcm", "rate": 24000},
        "turn_detection": {"type": "server_vad"},
    }
