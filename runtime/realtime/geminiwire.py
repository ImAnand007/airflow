from __future__ import annotations

import json
from base64 import b64decode, b64encode
from collections.abc import Mapping, Sequence


class WireError(Exception):
    pass


CREATE_EVENT = "interaction.create"
TEXT_INPUT_EVENT = "input"
AUDIO_INPUT_EVENT = "input.audio.append"
PICTURE_INPUT_EVENT = "input.video.append"
FUNCTION_RESULT_EVENT = "function_result"
CANCEL_EVENT = "interaction.cancel"

CREATED_EVENT = "interaction.created"
CONNECTED_EVENT = "interaction.connected"
STATUS_EVENT = "interaction.status_update"
FUNCTION_CALL_EVENT = "function_call"
AUDIO_START_EVENT = "output.audio.start"
AUDIO_APPEND_EVENT = "output.audio.append"
AUDIO_STOP_EVENT = "output.audio.stop"
TRANSCRIPT_START_EVENT = "output.transcript.start"
TRANSCRIPT_DELTA_EVENT = "output.transcript.delta"
TRANSCRIPT_STOP_EVENT = "output.transcript.stop"
INTERRUPTED_EVENT = "output.interrupted"
ERROR_EVENT = "error"
RECONNECTION_EVENT = "interaction.requires_reconnection"
COMPLETED_EVENT = "interaction.completed"
CANCELLED_EVENT = "interaction.cancelled"
MEDIA_ACTIVE_EVENT = "media.active"
MEDIA_STANDBY_EVENT = "media.standby"
USAGE_EVENT = "usage_update"

STEP_EVENTS = frozenset(("step.start", "step.delta", "step.stop"))
IGNORED_EVENTS = frozenset((
    CREATED_EVENT, CONNECTED_EVENT, AUDIO_START_EVENT, AUDIO_STOP_EVENT, TRANSCRIPT_STOP_EVENT,
    MEDIA_ACTIVE_EVENT, MEDIA_STANDBY_EVENT, USAGE_EVENT,
))
FAILURE_EVENTS = frozenset((ERROR_EVENT, RECONNECTION_EVENT))
CLOSING_EVENTS = frozenset((COMPLETED_EVENT, CANCELLED_EVENT))

EVENT_TYPE_FIELD = "event_type"
MODEL_FIELD = "model"
STORE_FIELD = "store"
SYSTEM_INSTRUCTION_FIELD = "system_instruction"
TOOLS_FIELD = "tools"
GENERATION_CONFIG_FIELD = "generation_config"
AUDIO_CONFIG_FIELD = "audio_config"
INPUT_STREAM_FIELD = "input_stream"
SPEECH_CONFIG_FIELD = "speech_config"
RESPONSE_MODALITIES_FIELD = "response_modalities"
LANGUAGE_FIELD = "language"
CONTENT_FIELD = "content"
TYPE_FIELD = "type"
TEXT_FIELD = "text"
DATA_FIELD = "data"
MIME_TYPE_FIELD = "mime_type"
NAME_FIELD = "name"
DESCRIPTION_FIELD = "description"
PARAMETERS_FIELD = "parameters"
CALL_ID_FIELD = "call_id"
RESULT_FIELD = "result"
IS_ERROR_FIELD = "is_error"
ARGUMENTS_FIELD = "arguments"
SOURCE_FIELD = "source"
TRANSCRIPTION_TYPE_FIELD = "transcription_type"
STATUS_FIELD = "status"

TEXT_MODALITY = "text"
AUDIO_MODALITY = "audio"
FUNCTION_TOOL_TYPE = "function"
INPUT_AUDIO_MIME = "audio/pcm;rate=16000"
PICTURE_MIME = "image/jpeg"
INPUT_RATE = 16_000
OUTPUT_RATE = 24_000
MAX_EVENT_BYTES = 64 * 1024
MAX_EVENTS = 64
MAX_BYTES = 256 * 1024
MAX_SENT_BYTES = 1_048_576
MAX_CALL_ID_LENGTH = 128
USER_SOURCE = "user"
MODEL_SOURCE = "model"
INTERIM_TRANSCRIPTION = "interim"
IDLE_STATUS = "idle"
FAILED_STATUS = "failed"
CANCELLED_STATUS = "cancelled"
COMPLETED_STATUS = "completed"


def tool_declaration(name: str, description: str, parameters: Mapping[str, object]) -> dict[str, object]:
    """The function declaration a session setup advertises to the model."""
    return {
        TYPE_FIELD: FUNCTION_TOOL_TYPE,
        NAME_FIELD: name,
        DESCRIPTION_FIELD: description,
        PARAMETERS_FIELD: dict(parameters),
    }


def encode_create(model: str, instructions: str, tools: Sequence[Mapping[str, object]],
                  language: str, speaks: bool) -> dict[str, object]:
    """Build the interaction.create frame that opens the live session."""
    generation: dict[str, object] = {
        AUDIO_CONFIG_FIELD: {INPUT_STREAM_FIELD: INPUT_AUDIO_MIME},
        RESPONSE_MODALITIES_FIELD: [AUDIO_MODALITY] if speaks else [TEXT_MODALITY],
    }
    if speaks:
        generation[SPEECH_CONFIG_FIELD] = [_speech_config(language)]

    return {
        EVENT_TYPE_FIELD: CREATE_EVENT,
        MODEL_FIELD: model,
        STORE_FIELD: False,
        SYSTEM_INSTRUCTION_FIELD: instructions,
        TOOLS_FIELD: [dict(tool) for tool in tools],
        GENERATION_CONFIG_FIELD: generation,
    }


def _speech_config(language: str) -> dict[str, object]:
    if not language:
        return {}

    return {LANGUAGE_FIELD: language}


def encode_text(text: str) -> dict[str, object]:
    """A discrete typed or runtime text turn."""
    return {
        EVENT_TYPE_FIELD: TEXT_INPUT_EVENT,
        CONTENT_FIELD: [{TYPE_FIELD: TEXT_MODALITY, TEXT_FIELD: text}],
    }


def encode_audio(pcm16: bytes) -> dict[str, object]:
    """A microphone chunk as 16 kHz 16-bit mono PCM."""
    return {EVENT_TYPE_FIELD: AUDIO_INPUT_EVENT, DATA_FIELD: _base64(pcm16)}


def encode_picture(jpeg: bytes) -> dict[str, object]:
    """The newest screen picture as a JPEG frame."""
    return {
        EVENT_TYPE_FIELD: PICTURE_INPUT_EVENT,
        MIME_TYPE_FIELD: PICTURE_MIME,
        DATA_FIELD: _base64(jpeg),
    }


def encode_function_result(call_id: str, name: str, result: str) -> dict[str, object]:
    """The result of a tool the model asked for."""
    return {
        EVENT_TYPE_FIELD: FUNCTION_RESULT_EVENT,
        CALL_ID_FIELD: call_id,
        NAME_FIELD: name,
        IS_ERROR_FIELD: False,
        RESULT_FIELD: result,
    }


def encode_cancel() -> dict[str, object]:
    """The frame that ends an interaction."""
    return {EVENT_TYPE_FIELD: CANCEL_EVENT}


def encoded_size(text: str) -> int:
    """Return the UTF-8 byte length of a frame, raising WireError when it cannot encode."""
    try:
        return len(text.encode("utf-8"))
    except UnicodeEncodeError:
        raise WireError() from None


def parse_event(raw: object) -> dict[str, object]:
    """Parse one received frame, raising WireError when it is not a JSON object."""
    if not isinstance(raw, str):
        raise WireError()

    try:
        event = json.loads(raw)
    except (TypeError, ValueError):
        raise WireError() from None

    if not isinstance(event, dict):
        raise WireError()

    return event


def event_type(event: Mapping[str, object]) -> str:
    """The wire name of a server event."""
    value = event.get(EVENT_TYPE_FIELD)
    if not isinstance(value, str) or not value:
        raise WireError()

    return value


def transcript_text(event: Mapping[str, object]) -> str:
    """The text of a transcript delta, empty when the delta carries none."""
    value = event.get(TEXT_FIELD)
    if value is None:
        return ""
    if not isinstance(value, str):
        raise WireError()

    return value


def source(event: Mapping[str, object]) -> str:
    """Who a transcript belongs to: the user or the model."""
    value = event.get(SOURCE_FIELD)
    if not isinstance(value, str):
        raise WireError()

    return value


def transcription_is_interim(event: Mapping[str, object]) -> bool:
    """Whether a transcript delta is only an uncommitted hypothesis."""
    return event.get(TRANSCRIPTION_TYPE_FIELD) == INTERIM_TRANSCRIPTION


def audio_bytes(event: Mapping[str, object]) -> bytes:
    """Decode a base64 audio payload into PCM, raising WireError when it is malformed."""
    value = event.get(DATA_FIELD)
    if not isinstance(value, str) or not value:
        raise WireError()

    try:
        return b64decode(value, validate=True)
    except ValueError:
        raise WireError() from None


def call_id(event: Mapping[str, object]) -> str:
    """The id of a tool call."""
    return _required_string(event, CALL_ID_FIELD)


def tool_name(event: Mapping[str, object]) -> str:
    """The name of the tool the model asked for."""
    return _required_string(event, NAME_FIELD)


def arguments(event: Mapping[str, object]) -> Mapping[str, object]:
    """The arguments of a tool call, empty when the model sent none."""
    value = event.get(ARGUMENTS_FIELD)
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise WireError()

    return value


def status(event: Mapping[str, object]) -> str:
    """The status of an interaction update."""
    value = event.get(STATUS_FIELD)
    if not isinstance(value, str):
        raise WireError()

    return value


def _required_string(event: Mapping[str, object], field: str) -> str:
    value = event.get(field)
    if not isinstance(value, str) or not value:
        raise WireError()

    return value


def _base64(payload: bytes) -> str:
    return b64encode(payload).decode("ascii")
