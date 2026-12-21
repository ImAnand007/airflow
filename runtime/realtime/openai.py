from __future__ import annotations

import base64
import json
from collections.abc import Callable, Mapping
from contextlib import suppress
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from urllib.parse import quote

import yaml

from ..host.websocket import Socket
from ..lang import ROOT
from . import openaiwire
from .enums import EventKind
from .schema import RealtimeError, RealtimeEvent, SessionSetup, ToolSpec

NAME = "openai"
ENDPOINT_URL = "wss://api.openai.com/v1/realtime"
MODEL_PARAMETER = "model"
AUTHORIZATION_HEADER = "Authorization"
AUTHORIZATION_PREFIX = "Bearer "
IMAGE_URL_PREFIX = "data:image/jpeg;base64,"
PCM16_FORMAT = "pcm16"
SEND_TIMEOUT_SECONDS = 8.0
MAXIMUM_MESSAGES_PER_POLL = 256

EMPTY_MODEL_MESSAGE = "openai realtime: set a model id first"
EMPTY_API_KEY_MESSAGE = "openai realtime: set an api key first"
OPEN_FAILED_MESSAGE = "openai realtime: could not open the socket"
SEND_FAILED_MESSAGE = "openai realtime: could not send"
CLOSED_MESSAGE = "openai realtime: the session is closed"


@dataclass(frozen=True)
class _Settings:
    model: str
    voice: str
    transcription_model: str
    input_rate: int
    output_rate: int


@cache
def _settings() -> _Settings:
    data = yaml.safe_load(Path(ROOT, "data", "realtimeopenai.yaml").read_text(encoding="utf-8"))
    return _Settings(
        model=str(data.get("model") or ""),
        voice=str(data.get("voice") or ""),
        transcription_model=str(data.get("transcription_model") or ""),
        input_rate=int(data["input_rate"]),
        output_rate=int(data["output_rate"]),
    )


class OpenAIRealtime:
    name = NAME

    def __init__(self, open_socket: Callable[[str, Mapping[str, str]], Socket],
                 api_key: str, model: str, settings: _Settings | None = None) -> None:
        configuration = settings or _settings()
        self._open_socket = open_socket
        self._api_key = api_key
        self._model = model or configuration.model
        self._voice = configuration.voice
        self._transcription_model = configuration.transcription_model
        self._socket: Socket | None = None
        self._is_closed = False
        self._is_turn_open = False
        self._is_turn_cancelled = False
        self._is_response_requested = False
        self._is_local_request_active = False
        self._is_server_response_active = False
        self.input_rate = configuration.input_rate
        self.output_rate = configuration.output_rate

    def open(self, setup: SessionSetup) -> None:
        """Connect, configure the session and start the backend."""
        self._require_openable()

        try:
            socket = self._open_socket(self._url(), self._headers())
        except OSError:
            raise RealtimeError(OPEN_FAILED_MESSAGE) from None

        self._socket = socket

        try:
            self._send(self._session_update(setup))
        except RealtimeError:
            self.close()
            raise

    def send_audio(self, pcm16: bytes) -> None:
        """Send microphone audio: 16-bit mono PCM at `input_rate`."""
        if not pcm16:
            return

        self._send(openaiwire.client_event(openaiwire.INPUT_AUDIO_APPEND, audio=_encode(pcm16)))

    def send_picture(self, jpeg: bytes) -> None:
        """Send the newest screen picture as a user turn and ask for a reply."""
        if not jpeg:
            return

        image = {openaiwire.IMAGE_URL_KEY: IMAGE_URL_PREFIX + _encode(jpeg)}
        self._send_user_content(openaiwire.INPUT_IMAGE_CONTENT, image)

    def send_text(self, text: str) -> None:
        """Send typed user text as a user turn and ask for a reply."""
        if not text:
            return

        self._send_user_content(openaiwire.INPUT_TEXT_CONTENT, {openaiwire.TEXT_KEY: text})

    def begin_turn(self) -> None:
        """Open one turn whose items share a single response request."""
        if self._is_closed or self._is_turn_open:
            return

        self._is_turn_open = True
        self._is_turn_cancelled = False

    def flush_turn(self) -> None:
        """Close the open turn and request one response for its items."""
        if not self._is_turn_open:
            return

        self._is_turn_open = False
        if self._is_turn_cancelled:
            self._is_turn_cancelled = False
            self._is_response_requested = False
            return

        self._flush_response_request()

    def answer_tool(self, call_id: str, result: str) -> None:
        """Return a tool result and let the model continue."""
        if not call_id:
            raise RealtimeError(openaiwire.MALFORMED_CALL_MESSAGE)

        item = openaiwire.client_event(openaiwire.FUNCTION_CALL_OUTPUT_ITEM,
                                       call_id=call_id, output=result)
        self._send_item_and_response(item)

    def cancel_response(self) -> None:
        """Stop the reply in progress, used when the user talks over it."""
        if self._socket is None or self._is_closed:
            return

        self._is_turn_cancelled = True
        self._is_response_requested = False
        self._send(openaiwire.client_event(openaiwire.RESPONSE_CANCEL))

    def poll(self, timeout_in_seconds: float) -> list[RealtimeEvent]:
        """Return the events received so far, waiting at most the timeout for the first."""
        socket = self._socket
        if socket is None or self._is_closed:
            return []

        events = self._collect(socket, timeout_in_seconds)
        try:
            self._flush_response_request()
        except RealtimeError:
            events.append(RealtimeEvent(EventKind.CLOSED))
        return events

    def close(self) -> None:
        """Close the session. Never raises."""
        if self._is_closed:
            return

        self._shutdown()

    def _shutdown(self) -> None:
        self._is_closed = True
        self._is_turn_open = False
        self._is_turn_cancelled = False
        self._is_response_requested = False
        self._is_local_request_active = False
        self._is_server_response_active = False
        socket, self._socket = self._socket, None

        if socket is None:
            return

        with suppress(Exception):  # the session must close even when the socket fails
            socket.close()

    def _send_user_content(self, content_type: str, content: Mapping[str, object]) -> None:
        if not self._is_turn_open:
            self._is_turn_cancelled = False

        self._send_item_and_response(openaiwire.user_message_item(content_type, content))

    def _send_item_and_response(self, item: Mapping[str, object]) -> None:
        self._send(openaiwire.client_event(openaiwire.CONVERSATION_ITEM_CREATE, item=item))
        if self._is_turn_open:
            if not self._is_turn_cancelled:
                self._is_response_requested = True
            return

        if self._is_turn_cancelled:
            return

        self._is_response_requested = True
        self._flush_response_request()

    def _flush_response_request(self) -> None:
        if not self._is_response_requested or self._is_turn_open:
            return

        if self._is_local_request_active or self._is_server_response_active:
            return

        self._is_response_requested = False
        self._send(openaiwire.client_event(openaiwire.RESPONSE_CREATE))
        self._is_local_request_active = True

    def _require_openable(self) -> None:
        if not self._model:
            raise RealtimeError(EMPTY_MODEL_MESSAGE)

        if not self._api_key:
            raise RealtimeError(EMPTY_API_KEY_MESSAGE)

    def _url(self) -> str:
        return f"{ENDPOINT_URL}?{MODEL_PARAMETER}={quote(self._model, safe='')}"

    def _headers(self) -> dict[str, str]:
        return {AUTHORIZATION_HEADER: AUTHORIZATION_PREFIX + self._api_key}

    def _session_update(self, setup: SessionSetup) -> dict[str, object]:
        session: dict[str, object] = {
            openaiwire.INSTRUCTIONS_KEY: setup.instructions,
            openaiwire.TOOLS_KEY: [_tool_spec(tool) for tool in setup.tools],
            openaiwire.VOICE_KEY: self._voice,
            openaiwire.INPUT_AUDIO_FORMAT_KEY: PCM16_FORMAT,
            openaiwire.OUTPUT_AUDIO_FORMAT_KEY: PCM16_FORMAT,
            openaiwire.TURN_DETECTION_KEY: {openaiwire.EVENT_TYPE_KEY: openaiwire.SERVER_VAD},
        }

        if self._transcription_model:
            session[openaiwire.TRANSCRIPTION_KEY] = {MODEL_PARAMETER: self._transcription_model}

        return openaiwire.client_event(openaiwire.SESSION_UPDATE, session=session)

    def _send(self, event: Mapping[str, object]) -> None:
        socket = self._socket
        if socket is None or self._is_closed:
            raise RealtimeError(CLOSED_MESSAGE)

        try:
            socket.send(json.dumps(event, separators=(",", ":")), SEND_TIMEOUT_SECONDS)
        except (OSError, TimeoutError):
            self._shutdown()
            raise RealtimeError(SEND_FAILED_MESSAGE) from None

    def _collect(self, socket: Socket, timeout_in_seconds: float) -> list[RealtimeEvent]:
        events: list[RealtimeEvent] = []
        remaining = timeout_in_seconds
        received = 0

        while received < MAXIMUM_MESSAGES_PER_POLL:
            try:
                raw = socket.receive(remaining)
            except TimeoutError:
                break
            except OSError:
                self._shutdown()
                events.append(RealtimeEvent(EventKind.CLOSED))
                break

            received += 1
            decoded = openaiwire.decode(raw)
            was_active = self._is_local_request_active or self._is_server_response_active
            if decoded.is_response_created or decoded.is_response_done:
                self._is_local_request_active = False
                self._is_server_response_active = decoded.is_response_created
                if decoded.is_response_created and not self._is_turn_open and not was_active:
                    self._is_turn_cancelled = False

            events.extend(decoded.events)
            remaining = 0.0

        return events


def _tool_spec(tool: ToolSpec) -> dict[str, object]:
    return openaiwire.client_event(openaiwire.FUNCTION_TOOL, name=tool.name,
                                   description=tool.description, parameters=tool.parameters)


def _encode(payload: bytes) -> str:
    return base64.b64encode(payload).decode("ascii")
