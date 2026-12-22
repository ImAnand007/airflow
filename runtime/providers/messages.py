from __future__ import annotations

import json
from collections.abc import Iterable, Iterator
from dataclasses import dataclass

from ..completions import StreamFailure
from ..errors import BrainError
from ..usage import failure_status

MAXIMUM_EVENT_CHARACTERS = 64 * 1024
ANTHROPIC_VERSION = "2026-10-21"
_ERROR = "error"
_TEXT_DELTA = "text_delta"
_MESSAGE_START = "message_start"
_MESSAGE_DELTA = "message_delta"
_CONTENT_BLOCK_DELTA = "content_block_delta"


@dataclass(frozen=True)
class MessageEvent:
    text: str = ""
    usage: object = None
    stop_reason: str = ""


def _payload(line: str) -> str | None:
    stripped = line.strip()
    if not stripped.startswith("data:"):
        return None

    return stripped[len("data:"):].strip() or None


def _decoded(payload: str) -> dict[str, object]:
    if len(payload) > MAXIMUM_EVENT_CHARACTERS:
        raise StreamFailure()
    try:
        event = json.loads(payload)
    except (ValueError, RecursionError):
        raise StreamFailure() from None
    if not isinstance(event, dict):
        raise StreamFailure()

    return event


def _delta(event: dict[str, object]) -> dict[str, object]:
    delta = event.get("delta")
    return delta if isinstance(delta, dict) else {}


def _text(event: dict[str, object]) -> str:
    delta = _delta(event)
    if delta.get("type") != _TEXT_DELTA:
        return ""
    text = delta.get("text")
    if not isinstance(text, str):
        raise StreamFailure()

    return text


def _usage(event: dict[str, object]) -> object:
    if event.get("type") != _MESSAGE_START:
        return event.get("usage")
    message = event.get("message")

    return message.get("usage") if isinstance(message, dict) else None


def _stop_reason(event: dict[str, object]) -> str:
    reason = _delta(event).get("stop_reason")
    return reason if isinstance(reason, str) else ""


def message_events(lines: Iterable[str]) -> Iterator[MessageEvent]:
    """Read the Messages server-sent events: text deltas, usage and the stop reason out."""
    for line in lines:
        payload = _payload(line)
        if payload is None:
            continue
        event = _decoded(payload)
        kind = event.get("type")
        if kind == _ERROR:
            raise BrainError("anthropic failed", failure_status(event.get("error")))
        if kind in (_MESSAGE_START, _MESSAGE_DELTA):
            yield MessageEvent(usage=_usage(event), stop_reason=_stop_reason(event))
            continue
        if kind == _CONTENT_BLOCK_DELTA:
            text = _text(event)
            if text:
                yield MessageEvent(text=text)
