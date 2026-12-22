from __future__ import annotations

import json
import time
from collections.abc import Iterable, Iterator
from typing import TYPE_CHECKING

import httpx

from .accountrefusal import INVALID_REQUEST_STATUS, account_status
from .actions import Action, LineStream
from .errors import NO_CREDIT_STATUS, RATE_LIMIT_STATUS
from .replythought import AnswerText
from .usage import failure_status, fields, read_chat_usage

if TYPE_CHECKING:
    from .planner import Call

MAXIMUM_EVENT_CHARACTERS = 64 * 1024
MAXIMUM_REPLY_CHARACTERS = 256 * 1024
MAXIMUM_REFUSAL_CHARACTERS = 200
REASONING_MENTION = "reasoning"
PICTURE_REFUSAL = "image input is not supported"     # llama.cpp says it with a 500, as if the server had failed
TRUNCATED_FINISH_REASON = "length"
CUT_FINISH_REASONS = frozenset({TRUNCATED_FINISH_REASON, "content_filter", "error"})
_INCOMPLETE = object()


class StreamFailure(ValueError):
    def __init__(self, error: object = None) -> None:
        super().__init__("invalid completion stream")
        self.status_code = failure_status(error)
        self.is_malformed = error is None


def _error_of(response: httpx.Response) -> dict[str, object]:
    try:
        body = json.loads(response.read())
    except (ValueError, RecursionError, httpx.HTTPError, httpx.StreamError):
        return {}
    if isinstance(body, list) and len(body) == 1:     # Gemini wraps the error of its chat endpoint in a list
        body = body[0]

    return fields(fields(body).get("error"))


def refusal_status(response: httpx.Response) -> int:
    """The status of a refusal, read as what it says when its vendor reports the account with another one."""
    if response.status_code == RATE_LIMIT_STATUS and failure_status(_error_of(response)) == NO_CREDIT_STATUS:
        return NO_CREDIT_STATUS
    if response.status_code == INVALID_REQUEST_STATUS:
        return account_status(_error_of(response)) or INVALID_REQUEST_STATUS

    return response.status_code


def _message_of(response: httpx.Response) -> str | None:
    message = _error_of(response).get("message")
    if not isinstance(message, str) or not message.strip():
        return None

    return message


def refusal_reason(response: httpx.Response) -> str | None:
    """The provider's own short reason for refusing a request, cut and escaped for display."""
    message = _message_of(response)
    if message is None:
        return None

    from .axtree import untrusted_text

    return untrusted_text(message, MAXIMUM_REFUSAL_CHARACTERS)


def refusal_mentions_reasoning(response: httpx.Response) -> bool:
    """Whether the vendor's own refusal message names reasoning, the only reason to remember one."""
    message = _message_of(response)

    return message is not None and REASONING_MENTION in message.lower()


def refuses_pictures(response: httpx.Response) -> bool:
    """Whether the server itself says that the model it serves reads no pictures, whatever the status."""
    message = _message_of(response)

    return message is not None and PICTURE_REFUSAL in message.lower()


def _without_line_ending(line: str) -> str:
    if line.endswith("\n"):
        line = line[:-1]
    if line.endswith("\r"):
        line = line[:-1]
    return line


def _data_payload(line: str) -> str:
    value = line[5:]
    return value[1:] if value.startswith(" ") else value


def _try_decode(payload: str) -> object:
    try:
        return json.loads(payload)
    except (ValueError, RecursionError):
        return _INCOMPLETE


def _validate_event(event: object) -> dict[str, object]:
    if not isinstance(event, dict):
        raise StreamFailure()
    if event.get("error") is not None:
        raise StreamFailure(fields(event).get("error"))
    return event


def _parse_segments(segments: list[str]) -> dict[str, object]:
    decoded = _try_decode("\n".join(segments))
    if decoded is _INCOMPLETE:
        raise StreamFailure()
    return _validate_event(decoded)


def _accept_payload(segments: list[str], buffered_characters: int,
                    payload: str) -> tuple[list[str], int, dict[str, object] | None]:
    if not segments:
        if len(payload) > MAXIMUM_EVENT_CHARACTERS:
            raise StreamFailure()
        decoded = _try_decode(payload)
        if decoded is _INCOMPLETE:
            return [payload], len(payload), None
        return [], 0, _validate_event(decoded)

    total_characters = buffered_characters + 1 + len(payload)
    if total_characters > MAXIMUM_EVENT_CHARACTERS:
        raise StreamFailure()
    candidate = "\n".join((*segments, payload))
    decoded = _try_decode(candidate)
    if decoded is _INCOMPLETE:
        return [*segments, payload], total_characters, None
    return [], 0, _validate_event(decoded)


def _events(lines: Iterable[str]) -> Iterator[dict[str, object] | None]:
    segments: list[str] = []
    buffered_characters = 0
    for raw_line in lines:
        line = _without_line_ending(raw_line)
        if not line.strip():
            if segments:
                yield _parse_segments(segments)
                segments = []
                buffered_characters = 0
            continue
        if not line.startswith("data:"):
            continue

        payload = _data_payload(line)
        if payload.strip() == "[DONE]":
            if segments:
                raise StreamFailure()
            yield None
            return

        segments, buffered_characters, event = _accept_payload(segments, buffered_characters, payload)
        if event is not None:
            yield event

    if segments:
        yield _parse_segments(segments)


def _text_part(part: object) -> str:
    if not isinstance(part, dict) or part.get("type") != "text":
        raise StreamFailure()
    text = part.get("text")
    if not isinstance(text, str):
        raise StreamFailure()
    return text


def _content(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if not isinstance(value, list):
        raise StreamFailure()
    return "".join(_text_part(part) for part in value)


def _finish_reason(value: object) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise StreamFailure()
    return value


def _delta(choice: dict[str, object]) -> dict[str, object]:
    delta = choice.get("delta")
    if delta is None:
        return {}
    if not isinstance(delta, dict):
        raise StreamFailure()
    if delta.get("error") is not None:
        raise StreamFailure(delta.get("error"))
    return delta


def _choice(event: dict[str, object]) -> tuple[str, str]:
    choices = event.get("choices", [])
    if not isinstance(choices, list) or len(choices) > 1:
        raise StreamFailure()
    if not choices:
        return "", ""

    choice = choices[0]
    if not isinstance(choice, dict) or not choice:
        raise StreamFailure(fields(choice).get("error"))
    if choice.get("error") is not None:
        raise StreamFailure(choice.get("error"))

    reason = _finish_reason(choice.get("finish_reason"))
    text = _content(_delta(choice).get("content"))
    return reason, text


def _next_finish_reason(ended: str, reason: str) -> str:
    """Keep the first finish reason and reject a conflicting one."""
    if not ended:
        return reason or ended
    if reason and reason != ended:
        raise StreamFailure()

    return ended


CUT_REPLY = "the reply was cut at its limit before any action"


class ReplyCut(Exception):
    """The reply ended at its limit before it gave one whole line."""

    def __init__(self, truncated: bool = False, is_lost: bool = False) -> None:
        """Keep whether the model ran out of room, which more room can answer, or the reply never said how it ended."""
        super().__init__("the reply ended before any whole line")
        self.truncated, self.is_lost = truncated, is_lost


def actions_from_stream(lines: Iterable[str], call: Call, started: float) -> Iterator[Action]:
    """Emit complete action lines without ever executing a truncated final line."""
    stream, answer = LineStream(), AnswerText()
    received = 0
    call.errors = stream.errors
    ended = ""
    closed = False

    for event in _events(lines):
        if event is None:
            closed = True
            break

        read_chat_usage(call, event)
        reason, text = _choice(event)
        if ended and text:
            raise StreamFailure()
        ended = _next_finish_reason(ended, reason)
        if not text:
            continue
        received += len(text)
        if received > MAXIMUM_REPLY_CHARACTERS:
            raise StreamFailure()
        if call.ms_first_token is None:
            call.ms_first_token = round((time.perf_counter() - started) * 1e3, 1)

        yield from _said(answer.feed(text), stream, call, started)

    yield from _said(answer.finish(), stream, call, started)
    call.is_whole = closed or bool(ended)
    call.cut = ended in CUT_FINISH_REASONS if ended else not closed
    if call.cut and call.ms_first_line is None:
        raise ReplyCut(ended == TRUNCATED_FINISH_REASON, is_lost=not ended)
    if call.cut and stream.buf.strip():
        stream.errors.append("unfinished line not run")
        return

    yield from _timed(stream.finish(), call, started)


def _said(text: str, stream: LineStream, call: Call, started: float) -> Iterator[Action]:
    call.text += text
    yield from _timed(stream.feed(text), call, started)


def _timed(actions: list[Action], call: Call, started: float) -> Iterator[Action]:
    if actions and call.ms_first_line is None:
        call.ms_first_line = round((time.perf_counter() - started) * 1e3, 1)
    yield from actions
