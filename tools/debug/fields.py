from __future__ import annotations

import math
import re
from itertools import combinations

from runtime.actions import DIRECTIONS, VERBS
from runtime.result import DONE, DRY, FAILED, NOOP, REFUSED, STALE, STOPPED

MAX_TIME_SECONDS = 1e12
MAX_TIMING_MS = 86_400_000.0
MAX_COST_USD = 1_000.0
MAX_COUNTER = 1_000_000
MAX_ITEMS = 200
MAX_SAMPLES = 32
MAX_LINE_CHARS = 256
MAX_STEP_CHARS = 128

RESULT_STATUSES = frozenset({DONE, FAILED, STALE, REFUSED, STOPPED, DRY, NOOP, "skipped"})
ACTION_STATUSES = RESULT_STATUSES | frozenset({"unknown"})
VERB_CODES = frozenset(VERBS)
DIRECTION_CODES = frozenset(DIRECTIONS)
KEY_CODES = frozenset({"enter", "delete"})
ACTION_KINDS = frozenset({
    "button", "link", "textfield", "textarea", "searchfield", "checkbox", "radio", "popup",
    "menubutton", "combobox", "slider", "row", "cell", "tab", "disclosure", "menu", "menuitem",
    "switch", "stepper", "colorwell", "dockitem", "datefield", "table", "outline", "list",
    "browser", "grid", "column", "icon", "securefield", "canvas", "text", "statictext",
})
DEBUG_EVENTS = frozenset({"start", "plan", "dispatch", "result", "end"})
TIERS = frozenset({"fast", "thinking"})
USAGE_ROUTINGS = frozenset({"default", "latency", "nitro"})
DECISION_ROUTES = frozenset({
    "local", "cloud", "remembered", "surface", "pointer", "point", "outcome",
    "local+look", "cloud+look", "local+look+scroll", "cloud+look+scroll",
})
DECISION_INTENTS = frozenset({
    "open", "search", "scroll", "other", "none", "ask", "task", "play", "window",
    "player", "repeat", "recipe", "goal", "text", "answer", "want",
})
ADDRESSING_MODES = frozenset({"hold", "always"})
DEIXIS_TIMES = frozenset({"exact", "approximate"})
IGNORED_VALUES = {"not addressed": "not_addressed"}
ADDRESSING_REASONS = {
    "not addressed": "not_addressed",
    "no judge": "no_judge",
    "the judge failed": "judge_failed",
    "the judge gave no answer": "no_answer",
    "the judge gave no probability": "no_probability",
    "the local judge answered": "local_judge",
}
PICTURE_FAILURES = frozenset({"omitted", "permission", "budget", "capture", "identity", "send"})

_STRUCTURAL_KINDS = ("focus", "window", "geometry", "content", "dialog", "visual")
_STRUCTURAL_REASONS = frozenset(
    "structure_" + "_".join(kinds)
    for size in range(1, len(_STRUCTURAL_KINDS) + 1)
    for kinds in combinations(_STRUCTURAL_KINDS, size)
)
STALE_REASONS = _STRUCTURAL_REASONS | frozenset({
    "generation", "chain", "chain_target", "geometry", "stopped", "missing_view", "watch_lost",
    "identity", "capture_lost", "region", "query_changed", "selection", "content",
    "refresh_failed", "destination", "changed_during_refresh", "unstable_refresh",
    "observer_lost", "missing_revision", "changed_during_read",
})

ERROR_MESSAGES = {
    "the task stopped because it repeated actions without progress": "no_progress",
    "the requested result could not be verified": "unverifiable",
    "the requested goal is not visible on this screen": "unobservable",
    "the request reached its action limit": "step_limit",
    "the request reached its time or cost limit": "spent",
    "nothing changed while waiting": "idle_rounds",
    "the planner gave no action": "no_action",
    "the request carried an unmasked secret": "unmasked_secret",
    "the app in front is not answering": "unresponsive",
    "its window was closed": "window_closed",
    "the scroll was interrupted": "interrupted",
}
_ERROR_PATTERNS = (
    (re.compile(r"the request reached its time limit of \d+ seconds"), "time_limit"),
    (re.compile(r"the request reached its cost limit of \d+(?:\.\d+)? dollars"), "cost_limit"),
    (re.compile(r"no action in \d+ rounds"), "idle_rounds"),
    (
        re.compile(r"nothing was done: the planner declared the request finished before any action"),
        "nothing_done",
    ),
    (
        re.compile(r"the reply could not be shown \((?:done|failed|stale|refused|stopped|dry_run|noop)\)"),
        "reply_failed",
    ),
)
_HEX_DIGITS = frozenset("0123456789abcdef")


def _clamp(value: object, minimum: float, maximum: float) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        if value < minimum:
            return float(minimum)
        if value > maximum:
            return float(maximum)
        return float(value)
    if isinstance(value, float) and math.isfinite(value):
        return min(max(value, minimum), maximum)
    return None


def bounded_time(value: object) -> float | None:
    """Clamp a finite Unix timestamp to the supported range, or return None."""
    return _clamp(value, 0.0, MAX_TIME_SECONDS)


def bounded_timing(value: object, allow_negative: bool = False) -> float | None:
    """Clamp a finite duration in milliseconds, or return None."""
    return _clamp(value, -MAX_TIMING_MS if allow_negative else 0.0, MAX_TIMING_MS)


def bounded_count(value: object) -> int | None:
    """Clamp a non-boolean integer counter to its supported range, or return None."""
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return min(max(value, 0), MAX_COUNTER)


def bounded_cost(value: object) -> float | None:
    """Clamp a finite cost in dollars to its supported range, or return None."""
    return _clamp(value, 0.0, MAX_COST_USD)


def allowed_code(value: object, allowed: frozenset[str]) -> str | None:
    """Return the value only when it is a string in the exact allowlist."""
    if isinstance(value, str) and value in allowed:
        return value
    return None


def flag(value: object) -> bool | None:
    """Return a boolean flag unchanged, or None for any other object."""
    return value if isinstance(value, bool) else None


def allowed_run(value: object) -> str | None:
    """Return a 16-character lowercase hexadecimal run identifier, else None."""
    if isinstance(value, str) and len(value) == 16 and all(character in _HEX_DIGITS for character in value):
        return value
    return None


def row_time(source: str, row: dict[str, object]) -> float:
    """Return a bounded Unix timestamp from the row, zero when missing or invalid."""
    key = "t" if source == "usage" else "time"
    timestamp = bounded_time(row.get(key))
    if timestamp is None and key == "t":
        timestamp = bounded_time(row.get("time"))
    return 0.0 if timestamp is None else timestamp


def error_category(value: object) -> str | None:
    """Map a known runtime error to a fixed category, never echoing the text."""
    if isinstance(value, str):
        if not value:
            return None
        if value in ERROR_MESSAGES:
            return ERROR_MESSAGES[value]
        for pattern, category in _ERROR_PATTERNS:
            if pattern.fullmatch(value):
                return category
        return "unknown"
    if value:
        return "unknown"
    return None


def _line_verb(line: object) -> str | None:
    if not isinstance(line, str):
        return None
    parts = line[:MAX_LINE_CHARS].lstrip().split(None, 1)
    if not parts:
        return None
    return parts[0] if parts[0] in VERB_CODES else None


def _allowed_key(line: object, verb: str) -> str | None:
    if verb != "key" or not isinstance(line, str) or len(line) > MAX_LINE_CHARS:
        return None
    parts = line.lstrip().split()
    if len(parts) != 2 or parts[0] != "key":
        return None
    return parts[1] if parts[1] in KEY_CODES else None


def _allowed_direction(line: object, verb: str) -> str | None:
    if verb != "scroll" or not isinstance(line, str) or len(line) > MAX_LINE_CHARS:
        return None
    parts = line.split(" ")
    if len(parts) != 2 or parts[0] != "scroll":
        return None
    return parts[1] if parts[1] in DIRECTION_CODES else None


def project_action(entry: object) -> dict[str, object] | None:
    """Project one action entry into allowlisted codes and bounded numbers."""
    if not isinstance(entry, dict):
        return None
    line = entry.get("line")
    verb = allowed_code(entry.get("verb"), VERB_CODES) or _line_verb(line)
    status = allowed_code(entry.get("status"), ACTION_STATUSES) or "unknown"
    result: dict[str, object] = {"status": status}
    if verb is not None:
        result["verb"] = verb
        key = _allowed_key(line, verb)
        if key is not None:
            result["key"] = key
        direction = _allowed_direction(line, verb)
        if direction is not None:
            result["direction"] = direction
    kind = allowed_code(entry.get("kind"), ACTION_KINDS)
    if kind is not None:
        result["kind"] = kind
    duration_in_milliseconds = bounded_timing(entry.get("ms"))
    if duration_in_milliseconds is not None:
        result["ms"] = duration_in_milliseconds
    offset_in_milliseconds = bounded_timing(entry.get("t"), allow_negative=True)
    if offset_in_milliseconds is not None:
        result["t"] = offset_in_milliseconds
    stale = allowed_code(entry.get("stale_reason"), STALE_REASONS)
    if stale is not None:
        result["stale_reason"] = stale
    return result


def project_call(entry: object) -> dict[str, object] | None:
    """Project one planner call entry, dropping provider, model and text."""
    if not isinstance(entry, dict):
        return None
    result: dict[str, object] = {}
    for name in ("ms_first_line", "ms_total"):
        value = bounded_timing(entry.get(name))
        if value is not None:
            result[name] = value
    for name in ("prompt_tokens", "completion_tokens", "cached_tokens", "elements_sent", "elements_dropped"):
        value = bounded_count(entry.get(name))
        if value is not None:
            result[name] = value
    for name in ("picture_omitted", "cut"):
        value = flag(entry.get(name))
        if value is not None:
            result[name] = value
    tier = allowed_code(entry.get("tier"), TIERS)
    if tier is not None:
        result["tier"] = tier
    cost = bounded_cost(entry.get("cost_usd"))
    if cost is not None:
        result["cost_usd"] = cost
    return result or None


def project_step(entry: object) -> dict[str, object] | None:
    """Project one decision step string of the form verb:status."""
    if not isinstance(entry, str):
        return None
    verb, separator, status = entry[:MAX_STEP_CHARS].partition(":")
    verb = verb.strip()
    if verb not in VERB_CODES:
        return None
    code = allowed_code(status.strip(), ACTION_STATUSES) if separator else None
    return {"verb": verb, "status": code or "unknown"}
