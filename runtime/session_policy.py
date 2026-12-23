from __future__ import annotations

import inspect
import re
from dataclasses import asdict, replace

from . import environment, host, me, vision
from .appnotes import store
from .session_types import Report

# Quoted action arguments and detail values are payloads. Also matches escaped quotes so a
# payload with a quote inside cannot leave its tail in the log.
_QUOTED = re.compile(r'"(?:[^"\\]|\\.)*"')
_PLACEHOLDER = re.compile(r"\{secret\.\d+\}")
UNMASKED_SECRET_ERROR = "the request carried an unmasked secret"


def load_waits() -> dict:
    """data/fast.yaml: waits."""
    from .fast import config
    return config().get("waits") or {}


def load_app_notes() -> list:
    """The stored app notes, or none when the file cannot be read safely."""
    try:
        return store.load()
    except OSError:
        return []


def recognize_lines(encoded: bytes) -> list[tuple[str, list[float]]]:
    """Recognize whole lines in a previously authorized image through the current host."""
    try:
        return host.current().pixels.recognize_lines(encoded)
    except (AttributeError, ImportError, NotImplementedError, OSError, RuntimeError, TypeError, ValueError):
        return []


def keep_words() -> bool:
    """Whether the owner explicitly asked the logs to keep the words (AIRFLOW_LOG=full)."""
    return environment.variable("LOG") == "full"


def redact_line(line: str) -> str:
    """Remove every quoted payload from an action or error line before it is shown or saved."""
    return _QUOTED.sub('"…"', line or "")


def public_action_line(line: str) -> str:
    """The form of an action line that is safe for default logs and display."""
    return line if keep_words() else redact_line(line)


def refuses_unmasked(report: Report) -> bool:
    """Whether a request for a cloud planner still carries a secret as it was said, which ends it here."""
    try:
        masked, secrets = me.mask_secrets(report.transcript, report.lang)
    except Exception:  # noqa: BLE001  fail closed when masking is unavailable
        masked, secrets = "", [""]
    if all(_PLACEHOLDER.fullmatch(value) for value in secrets):
        return False

    report.transcript, report.stopped = masked, True
    report.note = report.error = UNMASKED_SECRET_ERROR

    return True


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
        # asks for it (AIRFLOW_LOG=full): by default the log is timings and outcomes only.
        fields["transcript"] = ""
        fields["answer"] = ""
        fields["repeated"] = redact_line(fields.get("repeated", ""))
        fields["error"] = redact_line(fields.get("error", ""))
        for action in fields["actions"]:
            action["line"] = redact_line(action["line"])
            action["detail"] = ""
            action.pop("label", None)
            action.pop("effect", None)
        for call in fields["brain_calls"]:
            call.pop("text", None)
    return fields
