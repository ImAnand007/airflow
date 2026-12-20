from __future__ import annotations

import inspect
import re
from dataclasses import asdict, replace

from . import environment, host, vision
from .session_types import Report
from .revision import is_same_one

# Quoted action arguments and detail values are payloads. Also matches escaped quotes so a
# payload with a quote inside cannot leave its tail in the log.
_QUOTED = re.compile(r'"(?:[^"\\]|\\.)*"')


def recognize_lines(encoded: bytes) -> list[tuple[str, list[float]]]:
    """Recognize whole lines in a previously authorized image through the current host."""
    try:
        return host.current().pixels.recognize_lines(encoded)
    except (AttributeError, ImportError, NotImplementedError, OSError, RuntimeError, TypeError, ValueError):
        return []


def keep_words() -> bool:
    """Whether the owner explicitly asked the logs to keep the words (FREEFALL_LOG=full)."""
    return environment.variable("LOG") == "full"


def redact_line(line: str) -> str:
    """Remove every quoted payload from an action or error line before it is shown or saved."""
    return _QUOTED.sub('"…"', line or "")


def public_action_line(line: str) -> str:
    """The form of an action line that is safe for default logs and display."""
    return line if keep_words() else redact_line(line)


def still_applies(before, after, action) -> bool:
    """Whether the next line of a reply can still be run after the screen was touched."""
    if (before.app or {}).get("bundle_id") != (after.app or {}).get("bundle_id") or before.window != after.window:
        return False
    if action.target is None:
        return len(before.elements) == len(after.elements)
    a, b = before.get(action.target), after.get(action.target)
    return a is not None and b is not None and is_same_one(a, b)


def takes_conversation(brain) -> bool:
    """Whether a planner can be handed the one exchange (runtime/conversation.py)."""
    try:
        return "conversation" in inspect.signature(brain.plan).parameters
    except (TypeError, ValueError):
        return False


def window_signature(snapshot) -> tuple:
    """What a window shows, without its app's menus."""
    return ((snapshot.app or {}).get("bundle_id"), snapshot.window, snapshot.dialog,
            tuple((element.kind, element.label, element.focused, element.selected, element.marked)
                  for element in snapshot.elements if element.kind != "menu"))


def should_read_pixels(snapshot, look: bool, dry_run: bool) -> bool:
    """Whether the window's text is also read from its pixels (runtime/vision.py)."""
    if look:
        return True
    return not dry_run and not snapshot.scope and vision.needed(snapshot)


def log_fields(report: Report, include_words: bool) -> dict[str, object]:
    """Exclude transient screen references and apply the local logging preference."""
    fields = asdict(replace(report, seen=None))      # the screen it read is for whoever is asked next, never for the log
    fields.pop("seen", None)
    for call in fields["brain_calls"]:
        call.pop("_id", None)
    if not include_words:
        # What was said, shown and typed stays out of the file unless the owner explicitly
        # asks for it (FREEFALL_LOG=full): by default the log is timings and outcomes only.
        fields["transcript"] = ""
        fields["answer"] = ""
        fields["repeated"] = redact_line(fields.get("repeated", ""))
        fields["error"] = redact_line(fields.get("error", ""))
        for action in fields["actions"]:
            action["line"] = redact_line(action["line"])
            action["detail"] = ""
            action.pop("label", None)
        for call in fields["brain_calls"]:
            call.pop("text", None)
    return fields
