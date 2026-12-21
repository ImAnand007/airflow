from __future__ import annotations

from .enums import Mode
from .names import (ACT_TOOL, JUDGE_TOOL, OBSERVE_TOOL, RUN_TASK_TOOL, SET_MODE_TOOL, STOP_TOOL, TASKS_TOOL,
                    TASK_STATUS_TOOL)

_MODES = tuple(mode.value for mode in Mode)


def _object(properties: dict, required: tuple[str, ...] = ()) -> dict:
    return {"type": "object", "properties": properties, "required": list(required), "additionalProperties": False}


def _string(description: str) -> dict:
    return {"type": "string", "description": description}


_LANGUAGE = _string("The language of the request as a pack code in data/lang, or auto to detect it.")

SCHEMAS: dict[str, dict] = {
    OBSERVE_TOOL: _object({
        "include_picture": {"type": "boolean", "description": "Also return a picture of the window as an image block."},
    }),
    RUN_TASK_TOOL: _object({"text": _string("The task, written the way it would be spoken."), "language": _LANGUAGE},
                           ("text",)),
    TASK_STATUS_TOOL: _object({"id": _string("The identifier a task was started with.")}, ("id",)),
    TASKS_TOOL: _object({}),
    ACT_TOOL: _object({
        "lines": {"type": "array", "items": {"type": "string"},
                  "description": "Action lines, exactly as the voice loop writes them."},
        "language": _LANGUAGE,
        "observe_after": {"type": "boolean",
                          "description": "Return the screen as it is after the batch, when every line succeeded."},
        "include_picture": {
            "type": "boolean",
            "description": "With observe_after, also return a picture of the window as an image block.",
        },
    }, ("lines",)),
    JUDGE_TOOL: _object({"question": _string("A yes or no question about what is on screen."), "language": _LANGUAGE},
                        ("question",)),
    STOP_TOOL: _object({}),
    SET_MODE_TOOL: _object({
        "mode": {"type": "string", "enum": list(_MODES),
                 "description": "act runs actions, guide only describes them, dry-run checks them without acting."},
    }, ("mode",)),
}
