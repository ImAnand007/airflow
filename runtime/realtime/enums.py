from __future__ import annotations

from enum import StrEnum


class EventKind(StrEnum):
    HEARD = "heard"
    SAID = "said"
    AUDIO = "audio"
    TOOL_CALL = "tool_call"
    SPEECH_STARTED = "speech_started"
    TURN_DONE = "turn_done"
    FAILED = "failed"
    CLOSED = "closed"
