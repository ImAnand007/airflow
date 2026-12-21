from __future__ import annotations

import json
import threading
from collections.abc import Callable, Mapping
from contextlib import suppress
from urllib.parse import quote

from ..host.websocket import Socket
from . import causes, openaisetup, openaiwire, settings as tool_settings
from .codes import LIVE_KEY, LIVE_SETUP
from .enums import EventKind
from .openaisetup import IMAGE_URL_PREFIX, MODEL_PARAMETER, Settings as _Settings, settings as _settings
from .responses import Responses
from .schema import RealtimeError, RealtimeEvent, SessionSetup

NAME = "openai"
ENDPOINT_URL = "wss://api.openai.com/v1/realtime"
AUTHORIZATION_HEADER = "Authorization"
AUTHORIZATION_PREFIX = "Bearer "
SEND_TIMEOUT_SECONDS = 8.0
MAXIMUM_MESSAGES_PER_POLL = 256

EMPTY_MODEL_MESSAGE = "openai realtime: set a model id first"
EMPTY_API_KEY_MESSAGE = "openai realtime: set an api key first"
OPEN_FAILED_MESSAGE = "openai realtime: could not open the socket"
SEND_FAILED_MESSAGE = "openai realtime: could not send"
CLOSED_MESSAGE = "openai realtime: the session is closed"


class OpenAIRealtime:
    name = NAME

    def __init__(self, open_socket: Callable[[str, Mapping[str, str]], Socket],
                 api_key: str, model: str, settings: _Settings | None = None) -> None:
        configuration = settings or _settings()
        self._open_socket = open_socket
        self._api_key = api_key
        self._model = model or configuration.model
        self._configuration = configuration
        self._lock = threading.Lock()
        self._response_send = threading.Lock()
        self._send_failed = False
        self._dispatch: Callable[[Callable[[], None]], None] = _dispatch_inline
        self._socket: Socket | None = None
        self._is_closed = False
        self._responses = Responses()
        self.input_rate = configuration.input_rate
        self.output_rate = configuration.output_rate

    def set_dispatch(self, dispatch: Callable[[Callable[[], None]], None]) -> None:
        """Set where receive-triggered sends run, defaulting to the calling thread."""
        with self._lock:
            self._dispatch = dispatch

    def suppress_response(self) -> None:
        """Suppress pending tool calls, results and continuations before a provider cancel."""
        self._responses.cancel()

    def open(self, setup: SessionSetup) -> None:
        """Connect, configure the session and start the backend."""
        self._require_openable()

        try:
            socket = self._open_socket(self._url(), self._headers())
        except OSError as error:
            raise causes.sanitised_error(OPEN_FAILED_MESSAGE, error) from None

        with self._lock:
            self._socket = socket

        try:
            self._send(openaisetup.session_update(setup, self._configuration))
        except RealtimeError:
            self.close()
            raise

    def send_audio(self, pcm16: bytes) -> None:
        """Send microphone audio: 16-bit mono PCM at `input_rate`."""
        if not pcm16:
            return

        self._send(openaiwire.client_event(openaiwire.INPUT_AUDIO_APPEND, audio=openaisetup.encode(pcm16)))

    def send_picture(self, jpeg: bytes) -> None:
        """Send the newest screen picture as a user turn and ask for a reply."""
        if not jpeg:
            return

        image = {openaiwire.IMAGE_URL_KEY: IMAGE_URL_PREFIX + openaisetup.encode(jpeg)}
        self._send_user_content(openaiwire.INPUT_IMAGE_CONTENT, image)

    def send_text(self, text: str) -> None:
        """Send typed user text as a user turn and ask for a reply."""
        if not text:
            return

        self._send_user_content(openaiwire.INPUT_TEXT_CONTENT, {openaiwire.TEXT_KEY: text})

    def begin_turn(self) -> None:
        """Open one turn whose items share a single response request."""
        self._responses.begin()

    def flush_turn(self) -> None:
        """Request a continuation when every tool has answered."""
        self._responses.finish()
        self._flush_response_request()

    def answer_tool(self, call_id: str, result: str) -> None:
        """Return a tool result and let the model continue."""
        if not call_id:
            raise RealtimeError(openaiwire.MALFORMED_CALL_MESSAGE)

        if self._responses.cancelled:
            result = tool_settings.result("interrupted")
        item = openaiwire.client_event(openaiwire.FUNCTION_CALL_OUTPUT_ITEM,
                                       call_id=call_id, output=result)
        self._send_item_and_response(item, call_id)

    def cancel_response(self) -> None:
        """Stop the reply in progress, used when the user talks over it."""
        with self._lock:
            if self._socket is None or self._is_closed:
                return

        if not self._responses.cancelled:
            self.suppress_response()
        with self._response_send:
            self._send(openaiwire.client_event(openaiwire.RESPONSE_CANCEL))

    def poll(self, timeout_in_seconds: float) -> list[RealtimeEvent]:
        """Return the events received so far, waiting at most the timeout for the first."""
        socket = self._socket_if_open()
        if socket is None:
            with self._lock:
                failed, self._send_failed = self._send_failed, False
            return [RealtimeEvent(EventKind.CLOSED)] if failed else []

        try:
            events = self._collect(socket, timeout_in_seconds)
            if all(event.kind == EventKind.TURN_DONE for event in events):
                self._dispatch_flush()
            return events
        except RealtimeError:
            with self._lock:
                self._send_failed = False
            return [RealtimeEvent(EventKind.CLOSED)]

    def close(self) -> None:
        """Close the session. Never raises."""
        self._shutdown()

    def _shutdown(self) -> None:
        with self._lock:
            if self._is_closed:
                return

            self._is_closed = True
            socket, self._socket = self._socket, None
            self._responses.reset()

        if socket is None:
            return

        with suppress(Exception):  # the session must close even when the socket fails
            socket.close()

    def _socket_if_open(self) -> Socket | None:
        with self._lock:
            if self._is_closed:
                return None

            return self._socket

    def _is_closed_now(self) -> bool:
        with self._lock:
            return self._is_closed

    def _submit(self, operation: Callable[[], None]) -> None:
        with self._lock:
            dispatch = self._dispatch

        dispatch(operation)

    def _send_user_content(self, content_type: str, content: Mapping[str, object]) -> None:
        if content_type == openaiwire.INPUT_TEXT_CONTENT:
            self._responses.user_message()

        self._send_item_and_response(openaiwire.user_message_item(content_type, content))

    def _send_item_and_response(self, item: Mapping[str, object], call_id: str = "") -> None:
        epoch = self._responses.item_epoch()
        self._send_item(item)
        self._responses.sent_item(call_id, epoch=epoch)
        self._flush_response_request(epoch)

    def _send_item(self, item: Mapping[str, object]) -> None:
        self._send(openaiwire.client_event(openaiwire.CONVERSATION_ITEM_CREATE, item=item))

    def _dispatch_flush(self) -> None:
        epoch = self._responses.ready_request_epoch()
        if epoch is None:
            return

        self._submit(lambda: self._flush_response_request(epoch))

    def _flush_response_request(self, epoch: int | None = None) -> None:
        with self._response_send:
            if self._is_closed_now() or not self._responses.take_request(epoch):
                return
            if self._responses.cancelled:
                self._responses.abandon_request()
                return
            self._send(openaiwire.client_event(openaiwire.RESPONSE_CREATE))

    def _require_openable(self) -> None:
        if not self._model:
            raise RealtimeError(EMPTY_MODEL_MESSAGE, LIVE_SETUP)

        if not self._api_key:
            raise RealtimeError(EMPTY_API_KEY_MESSAGE, LIVE_KEY)

    def _url(self) -> str:
        return f"{ENDPOINT_URL}?{MODEL_PARAMETER}={quote(self._model, safe='')}"

    def _headers(self) -> dict[str, str]:
        return {AUTHORIZATION_HEADER: AUTHORIZATION_PREFIX + self._api_key}

    def _send(self, event: Mapping[str, object]) -> None:
        with self._lock:
            socket = self._socket
            is_closed = self._is_closed

        if socket is None or is_closed:
            raise RealtimeError(CLOSED_MESSAGE)

        try:
            socket.send(json.dumps(event, separators=(",", ":")), SEND_TIMEOUT_SECONDS)
        except (OSError, TimeoutError) as error:
            with self._lock:
                self._send_failed = True
            self._shutdown()
            raise causes.sanitised_error(SEND_FAILED_MESSAGE, error) from None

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
            events.extend(self._received(decoded))
            remaining = 0.0

        return events

    def _received(self, decoded: openaiwire.Decoded) -> list[RealtimeEvent]:
        incoming = self._responses.receive(decoded)

        for call_id in incoming.interrupted_calls:
            self._dispatch_interrupted(call_id, incoming.epoch)

        return list(incoming.events)

    def _dispatch_interrupted(self, call_id: str, epoch: int) -> None:
        self._submit(lambda: self._answer_interrupted(call_id, epoch))

    def _answer_interrupted(self, call_id: str, epoch: int) -> None:
        if not self._responses.accepts_interrupted(epoch):
            return

        if self._is_closed_now():
            return

        item = openaiwire.client_event(openaiwire.FUNCTION_CALL_OUTPUT_ITEM,
                                       call_id=call_id, output=tool_settings.result("interrupted"))
        self._send_item(item)
        self._responses.sent_item(call_id, schedule_continuation=False)


def _dispatch_inline(operation: Callable[[], None]) -> None:
    operation()
