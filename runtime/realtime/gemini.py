from __future__ import annotations

import json
import logging
import os
from collections.abc import Callable, Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass
from functools import cache
from typing import TYPE_CHECKING

import yaml

from . import geminiwire
from .enums import EventKind
from .schema import RealtimeError, RealtimeEvent, SessionSetup, ToolSpec

if TYPE_CHECKING:
    from ..providers.live_exchange import LiveSocket


ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CONFIG_PATH = os.path.join(ROOT, "data", "realtime.yaml")
NAME = "gemini"
SEND_TIMEOUT_SECONDS = 8.0
CLOSE_TIMEOUT_SECONDS = 0.05
DRAIN_TIMEOUT_SECONDS = 0.02
FAILED_MESSAGE = "gemini live session failed"
NOT_OPEN_MESSAGE = "gemini live session is not open"
NO_MODEL_MESSAGE = "data/realtime.yaml names no gemini model"
NO_TOOL_MESSAGE = "no pending gemini tool call matches that id"
UNKNOWN_KIND_MESSAGE = "ignoring an unknown gemini event kind %s"
_CLOSING_KINDS = frozenset((EventKind.FAILED, EventKind.CLOSED))
_log = logging.getLogger(__name__)


@cache
def configured_model() -> str:
    """The Gemini model data/realtime.yaml selects, raising RealtimeError when it names none."""
    try:
        with open(CONFIG_PATH, encoding="utf-8") as stream:
            configuration = yaml.safe_load(stream) or {}
    except (OSError, yaml.YAMLError):
        raise RealtimeError(NO_MODEL_MESSAGE) from None

    block = configuration.get("gemini")
    model = block.get("model") if isinstance(block, dict) else None
    if not isinstance(model, str) or not model:
        raise RealtimeError(NO_MODEL_MESSAGE)

    return model


@dataclass
class _Budget:
    events: int = 0
    byte_count: int = 0


class GeminiLive:
    def __init__(self, open_socket: Callable[[str], LiveSocket], api_key: str,
                 model: str | None = None) -> None:
        self._open_socket = open_socket
        self._api_key = api_key
        self._model = model or configured_model()
        self._socket: LiveSocket | None = None
        self._is_open = False
        self._is_closed = False
        self._pending_tools: dict[str, str] = {}
        self._unknown_kinds: dict[str, int] = {}
        self.name = NAME
        self.input_rate = geminiwire.INPUT_RATE
        self.output_rate = geminiwire.OUTPUT_RATE

    def open(self, setup: SessionSetup) -> None:
        """Connect and configure the session. Raises RealtimeError when it cannot."""
        if self._is_closed:
            raise RealtimeError(NOT_OPEN_MESSAGE)
        if self._is_open:
            return

        self._socket = self._make_socket()
        self._is_open = True
        try:
            self._write(geminiwire.encode_create(self._model, setup.instructions, _declarations(setup.tools),
                                                 setup.language, setup.speaks))
        except RealtimeError:
            self._shutdown()
            raise

    def send_audio(self, pcm16: bytes) -> None:
        """Send microphone audio: 16-bit mono PCM at `input_rate`."""
        self._write(geminiwire.encode_audio(pcm16))

    def send_picture(self, jpeg: bytes) -> None:
        """Send the newest screen picture."""
        self._write(geminiwire.encode_picture(jpeg))

    def send_text(self, text: str) -> None:
        """Send typed user text or a runtime note as a user turn."""
        self._write(geminiwire.encode_text(text))

    def answer_tool(self, call_id: str, result: str) -> None:
        """Return a tool result and let the model continue."""
        name = self._pending_tools.get(call_id)
        if name is None:
            raise RealtimeError(NO_TOOL_MESSAGE)

        self._write(geminiwire.encode_function_result(call_id, name, result))
        self._pending_tools.pop(call_id, None)

    def cancel_response(self) -> None:
        """Stop the reply in progress. Gemini Live has no client frame for it.

        The server interrupts its own output when it hears the user and reports it as
        SPEECH_STARTED, which is where the runtime stops playback.
        """
        return None

    def poll(self, timeout_in_seconds: float) -> list[RealtimeEvent]:
        """Return the events received so far, waiting at most the timeout for the first."""
        if self._is_closed:
            return []

        socket = self._require_socket()
        events: list[RealtimeEvent] = []
        budget = _Budget()
        wait = max(0.0, timeout_in_seconds)
        while budget.events < geminiwire.MAX_EVENTS and budget.byte_count < geminiwire.MAX_BYTES:
            try:
                raw = socket.receive(wait)
            except TimeoutError:
                break
            except Exception:  # noqa: BLE001  sanitised so native errors never carry into events
                events.append(RealtimeEvent(EventKind.FAILED))
                self._shutdown()
                break

            wait = DRAIN_TIMEOUT_SECONDS
            try:
                if not self._absorb(raw, budget, events):
                    break
            except (RealtimeError, geminiwire.WireError):
                events.append(RealtimeEvent(EventKind.FAILED))
                self._shutdown()
                break

        return events

    def close(self) -> None:
        """Close the session. Never raises."""
        if self._is_closed:
            return

        socket = self._socket
        if socket is not None:
            cancel = json.dumps(geminiwire.encode_cancel(), separators=(",", ":"))
            with suppress(Exception):
                socket.send(cancel, CLOSE_TIMEOUT_SECONDS)

        self._shutdown()

    def _make_socket(self) -> LiveSocket:
        try:
            return self._open_socket(self._api_key)
        except RealtimeError:
            raise
        except Exception:  # noqa: BLE001  a native open error must not carry the key or URL
            raise RealtimeError(FAILED_MESSAGE) from None

    def _shutdown(self) -> None:
        self._is_closed = True
        socket, self._socket = self._socket, None
        if socket is None:
            return

        with suppress(Exception):
            socket.close()

    def _write(self, payload: Mapping[str, object]) -> None:
        socket = self._require_socket()
        text = json.dumps(payload, separators=(",", ":"))
        if _encoded_size(text) > geminiwire.MAX_SENT_BYTES:
            raise RealtimeError(FAILED_MESSAGE)

        try:
            socket.send(text, SEND_TIMEOUT_SECONDS)
        except Exception:  # noqa: BLE001  sanitised so native errors never reach the caller
            raise RealtimeError(FAILED_MESSAGE) from None

    def _require_socket(self) -> LiveSocket:
        if self._is_closed or not self._is_open or self._socket is None:
            raise RealtimeError(NOT_OPEN_MESSAGE)

        return self._socket

    def _absorb(self, raw: object, budget: _Budget, events: list[RealtimeEvent]) -> bool:
        event = self._decode(raw, budget)
        for decoded in self._describe(event):
            events.append(decoded)
            if decoded.kind in _CLOSING_KINDS:
                self._shutdown()
                return False

        return True

    def _decode(self, raw: object, budget: _Budget) -> Mapping[str, object]:
        if not isinstance(raw, str):
            raise RealtimeError(FAILED_MESSAGE)

        size = _encoded_size(raw)
        if size > geminiwire.MAX_EVENT_BYTES:
            raise RealtimeError(FAILED_MESSAGE)
        budget.events += 1
        budget.byte_count += size

        try:
            return geminiwire.parse_event(raw)
        except geminiwire.WireError:
            raise RealtimeError(FAILED_MESSAGE) from None

    def _describe(self, event: Mapping[str, object]) -> list[RealtimeEvent]:
        kind = geminiwire.event_type(event)
        if kind in geminiwire.IGNORED_EVENTS or kind in geminiwire.STEP_EVENTS:
            return []
        if kind == geminiwire.FUNCTION_CALL_EVENT:
            return [self._tool_call(event)]
        if kind == geminiwire.AUDIO_APPEND_EVENT:
            return [RealtimeEvent(EventKind.AUDIO, audio=geminiwire.audio_bytes(event))]
        if kind == geminiwire.TRANSCRIPT_START_EVENT:
            if geminiwire.source(event) != geminiwire.USER_SOURCE:
                return []
            return [RealtimeEvent(EventKind.SPEECH_STARTED)]
        if kind == geminiwire.TRANSCRIPT_DELTA_EVENT:
            return _transcript(event)
        if kind == geminiwire.INTERRUPTED_EVENT:
            return [RealtimeEvent(EventKind.SPEECH_STARTED)]
        if kind == geminiwire.STATUS_EVENT:
            return _status(event)
        if kind in geminiwire.FAILURE_EVENTS:
            return [RealtimeEvent(EventKind.FAILED)]
        if kind in geminiwire.CLOSING_EVENTS:
            return [RealtimeEvent(EventKind.CLOSED)]

        count = self._unknown_kinds.get(kind, 0)
        self._unknown_kinds[kind] = count + 1
        if count == 0:
            _log.warning(UNKNOWN_KIND_MESSAGE, kind)

        return []

    def _tool_call(self, event: Mapping[str, object]) -> RealtimeEvent:
        call_id = geminiwire.call_id(event)
        if len(call_id) > geminiwire.MAX_CALL_ID_LENGTH:
            raise RealtimeError(FAILED_MESSAGE)

        name = geminiwire.tool_name(event)
        arguments = geminiwire.arguments(event)
        self._pending_tools[call_id] = name

        return RealtimeEvent(EventKind.TOOL_CALL, call_id=call_id, tool=name, arguments=arguments)


def _declarations(tools: Sequence[ToolSpec]) -> list[dict[str, object]]:
    return [geminiwire.tool_declaration(tool.name, tool.description, tool.parameters) for tool in tools]


def _transcript(event: Mapping[str, object]) -> list[RealtimeEvent]:
    if geminiwire.transcription_is_interim(event):
        return []

    text = geminiwire.transcript_text(event)
    if not text:
        return []

    if geminiwire.source(event) == geminiwire.USER_SOURCE:
        return [RealtimeEvent(EventKind.HEARD, text=text)]
    if geminiwire.source(event) == geminiwire.MODEL_SOURCE:
        return [RealtimeEvent(EventKind.SAID, text=text)]

    return []


def _status(event: Mapping[str, object]) -> list[RealtimeEvent]:
    status = geminiwire.status(event)
    if status == geminiwire.IDLE_STATUS:
        return [RealtimeEvent(EventKind.TURN_DONE)]
    if status == geminiwire.FAILED_STATUS:
        return [RealtimeEvent(EventKind.FAILED)]
    if status in (geminiwire.CANCELLED_STATUS, geminiwire.COMPLETED_STATUS):
        return [RealtimeEvent(EventKind.CLOSED)]

    return []


def _encoded_size(text: str) -> int:
    try:
        return len(text.encode("utf-8"))
    except UnicodeEncodeError:
        raise RealtimeError(FAILED_MESSAGE) from None
