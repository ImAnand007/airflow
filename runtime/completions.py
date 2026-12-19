from __future__ import annotations

import json
import time
from collections.abc import Iterable, Iterator
from typing import TYPE_CHECKING

from .actions import Action, LineStream
from .usage import failure_status, fields, read_chat_usage

if TYPE_CHECKING:
    from .planner import Call


class StreamFailure(ValueError):
    def __init__(self, error: object = None) -> None:
        super().__init__("invalid completion stream")
        self.status_code = failure_status(error)


def _events(lines: Iterable[str]) -> Iterator[dict[str, object] | None]:
    for line in lines:
        if not line.startswith("data:"):
            continue
        payload = line[5:].strip()
        if payload == "[DONE]":
            yield None
            return

        try:
            event = json.loads(payload)
        except (ValueError, RecursionError):
            raise StreamFailure() from None

        if not isinstance(event, dict) or event.get("error"):
            raise StreamFailure(fields(event).get("error"))
        yield event


def _choice(event: dict[str, object]) -> tuple[str, str]:
    choices = event.get("choices", [])
    if not isinstance(choices, list) or len(choices) > 1:
        raise StreamFailure()
    if not choices:
        return "", ""

    choice = fields(choices[0])
    if not choice or choice.get("error"):
        raise StreamFailure(choice.get("error"))

    reason = choice.get("finish_reason") or ""
    text = fields(choice.get("delta")).get("content") or ""
    if not isinstance(reason, str) or not isinstance(text, str):
        raise StreamFailure()

    return reason, text


def actions_from_stream(lines: Iterable[str], call: Call, started: float) -> Iterator[Action]:
    """Emit complete action lines without ever executing a truncated final line."""
    stream = LineStream()
    call.errors = stream.errors
    ended = ""
    closed = False

    for event in _events(lines):
        if event is None:
            closed = True
            break

        read_chat_usage(call, event)
        reason, text = _choice(event)
        ended = reason or ended
        if not text:
            continue
        if call.ms_first_token is None:
            call.ms_first_token = round((time.perf_counter() - started) * 1e3, 1)

        call.text += text
        yield from _timed(stream.feed(text), call, started)

    call.cut = ended != "stop" if ended else not closed
    if call.cut and stream.buf.strip():
        stream.errors.append("unfinished line not run")
        return

    yield from _timed(stream.finish(), call, started)


def _timed(actions: list[Action], call: Call, started: float) -> Iterator[Action]:
    if actions and call.ms_first_line is None:
        call.ms_first_line = round((time.perf_counter() - started) * 1e3, 1)
    yield from actions
