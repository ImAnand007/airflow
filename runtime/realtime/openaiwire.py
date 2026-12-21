from __future__ import annotations

import base64
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass

from .enums import EventKind
from .schema import RealtimeEvent

SESSION_UPDATE = "session.update"
INPUT_AUDIO_APPEND = "input_audio_buffer.append"
CONVERSATION_ITEM_CREATE = "conversation.item.create"
RESPONSE_CREATE = "response.create"
RESPONSE_CANCEL = "response.cancel"
RESPONSE_CREATED = "response.created"
RESPONSE_DONE = "response.done"

SPEECH_STARTED = ("input_audio_buffer.speech_started",)
HEARD = ("conversation.item.input_audio_transcription.completed",)
AUDIO_DELTA = ("response.audio.delta", "response.output_audio.delta")
TRANSCRIPT = (
    "response.audio_transcript.delta",
    "response.output_audio_transcript.delta",
    "response.audio_transcript.done",
    "response.output_audio_transcript.done",
)
TOOL_CALL = ("response.function_call_arguments.done",)
TURN_DONE = (RESPONSE_DONE,)
FAILED = ("error",)

EVENT_TYPE_KEY = "type"
SESSION_KEY = "session"
ITEM_KEY = "item"
AUDIO_KEY = "audio"
DELTA_KEY = "delta"
TRANSCRIPT_KEY = "transcript"
TEXT_KEY = "text"
CALL_ID_KEY = "call_id"
NAME_KEY = "name"
ARGUMENTS_KEY = "arguments"
ERROR_KEY = "error"
CODE_KEY = "code"
MESSAGE_KEY = "message"
INSTRUCTIONS_KEY = "instructions"
TOOLS_KEY = "tools"
VOICE_KEY = "voice"
TURN_DETECTION_KEY = "turn_detection"
TRANSCRIPTION_KEY = "input_audio_transcription"
INPUT_AUDIO_FORMAT_KEY = "input_audio_format"
OUTPUT_AUDIO_FORMAT_KEY = "output_audio_format"
DESCRIPTION_KEY = "description"
PARAMETERS_KEY = "parameters"
IMAGE_URL_KEY = "image_url"
OUTPUT_KEY = "output"
CONTENT_KEY = "content"
ROLE_KEY = "role"

FUNCTION_TOOL = "function"
MESSAGE_ITEM = "message"
USER_ROLE = "user"
FUNCTION_CALL_OUTPUT_ITEM = "function_call_output"
INPUT_TEXT_CONTENT = "input_text"
INPUT_IMAGE_CONTENT = "input_image"
SERVER_VAD = "server_vad"

MALFORMED_EVENT_MESSAGE = "openai realtime: malformed event"
MALFORMED_CALL_MESSAGE = "openai realtime: malformed tool call"
SERVER_ERROR_MESSAGE = "openai realtime: the server reported an error"
OVERLAP_CODE = "conversation_already_has_active_response"
NO_ACTIVE_CANCEL_CODE = "response_cancel_not_active"
NO_ACTIVE_CANCEL_PHRASE = "no active response found"
MAXIMUM_ERROR_LENGTH = 400


@dataclass(frozen=True)
class Decoded:
    events: tuple[RealtimeEvent, ...]
    is_response_created: bool = False
    is_response_done: bool = False
    overlap: bool = False
    completed: bool = False
    cancel_idle: bool = False
    is_tool: bool = False


def client_event(event_type: str, **fields: object) -> dict[str, object]:
    """Build a client event envelope with its wire type."""
    return {EVENT_TYPE_KEY: event_type, **fields}


def user_message_item(content_type: str, content: Mapping[str, object]) -> dict[str, object]:
    """Build a user message item whose content is an array of parts."""
    part = client_event(content_type, **content)
    return client_event(MESSAGE_ITEM, role=USER_ROLE, content=[part])


def decode(raw: object) -> Decoded:
    """Parse one received message into events and response lifecycle markers."""
    event = _parse_mapping(raw)
    if event is None:
        return Decoded((RealtimeEvent(EventKind.FAILED, text=MALFORMED_EVENT_MESSAGE),))

    name = event.get(EVENT_TYPE_KEY)
    if not isinstance(name, str):
        return Decoded(())

    error = event.get(ERROR_KEY)
    if name in FAILED and isinstance(error, Mapping) and error.get(CODE_KEY) == OVERLAP_CODE:
        return Decoded((), overlap=True)

    if name in FAILED and _is_no_active_cancel(error):
        return Decoded((), cancel_idle=True)
    response = event.get("response")
    status = response.get("status") if isinstance(response, Mapping) else None
    if name == RESPONSE_DONE and status == "failed":
        return Decoded((RealtimeEvent(EventKind.FAILED, text=SERVER_ERROR_MESSAGE),), is_response_done=True)
    is_created = name == RESPONSE_CREATED
    is_done = name == RESPONSE_DONE
    for aliases, translator in _TRANSLATORS:
        if name in aliases:
            translated = translator(event)
            events = () if translated is None else (translated,)
            return Decoded(events, is_created, is_done, completed=status == "completed", is_tool=name in TOOL_CALL)

    return Decoded((), is_created, is_done)


def _parse_mapping(raw: object) -> Mapping[str, object] | None:
    if not isinstance(raw, str):
        return None

    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return None

    if not isinstance(parsed, Mapping):
        return None

    return parsed


def _text_value(event: Mapping[str, object], key: str) -> str:
    value = event.get(key)
    return value if isinstance(value, str) else ""


def _speech_started(event: Mapping[str, object]) -> RealtimeEvent | None:
    return RealtimeEvent(EventKind.SPEECH_STARTED)


def _heard(event: Mapping[str, object]) -> RealtimeEvent | None:
    text = _text_value(event, TRANSCRIPT_KEY)
    return RealtimeEvent(EventKind.HEARD, text=text) if text else None


def _audio_delta(event: Mapping[str, object]) -> RealtimeEvent | None:
    delta = _text_value(event, DELTA_KEY)
    if not delta:
        return None

    try:
        audio = base64.b64decode(delta, validate=True)
    except ValueError:
        return RealtimeEvent(EventKind.FAILED, text=MALFORMED_EVENT_MESSAGE)

    return RealtimeEvent(EventKind.AUDIO, audio=audio)


def _said(event: Mapping[str, object]) -> RealtimeEvent | None:
    text = _text_value(event, TRANSCRIPT_KEY) or _text_value(event, DELTA_KEY)
    return RealtimeEvent(EventKind.SAID, text=text) if text else None


def _tool_call(event: Mapping[str, object]) -> RealtimeEvent | None:
    call_id = _text_value(event, CALL_ID_KEY)
    tool = _text_value(event, NAME_KEY)
    arguments = _parse_mapping(_text_value(event, ARGUMENTS_KEY) or None)
    if not call_id or not tool or arguments is None:
        return RealtimeEvent(EventKind.FAILED, text=MALFORMED_CALL_MESSAGE)

    return RealtimeEvent(EventKind.TOOL_CALL, call_id=call_id, tool=tool, arguments=arguments)


def _turn_done(event: Mapping[str, object]) -> RealtimeEvent | None:
    return RealtimeEvent(EventKind.TURN_DONE)


def _failed(event: Mapping[str, object]) -> RealtimeEvent | None:
    return RealtimeEvent(EventKind.FAILED, text=_error_text(event))


def _is_no_active_cancel(error: object) -> bool:
    if isinstance(error, Mapping):
        if error.get(CODE_KEY) is not None:
            return error.get(CODE_KEY) == NO_ACTIVE_CANCEL_CODE
        return _mentions_no_active_cancel(error.get(MESSAGE_KEY))

    return _mentions_no_active_cancel(error)


def _mentions_no_active_cancel(message: object) -> bool:
    return isinstance(message, str) and NO_ACTIVE_CANCEL_PHRASE in message.lower()


def _error_text(event: Mapping[str, object]) -> str:
    error = event.get(ERROR_KEY)

    if isinstance(error, Mapping):
        message = error.get(MESSAGE_KEY)
        if isinstance(message, str) and message:
            return message[:MAXIMUM_ERROR_LENGTH]

    if isinstance(error, str) and error:
        return error[:MAXIMUM_ERROR_LENGTH]

    return SERVER_ERROR_MESSAGE


_Translator = Callable[[Mapping[str, object]], RealtimeEvent | None]

_TRANSLATORS: tuple[tuple[tuple[str, ...], _Translator], ...] = (
    (SPEECH_STARTED, _speech_started),
    (HEARD, _heard),
    (AUDIO_DELTA, _audio_delta),
    (TRANSCRIPT, _said),
    (TOOL_CALL, _tool_call),
    (TURN_DONE, _turn_done),
    (FAILED, _failed),
)
