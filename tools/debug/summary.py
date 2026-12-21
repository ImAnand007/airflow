from __future__ import annotations

from collections.abc import Callable

from .fields import (
    ADDRESSING_MODES,
    ADDRESSING_REASONS,
    DECISION_INTENTS,
    DECISION_ROUTES,
    DEBUG_EVENTS,
    DEIXIS_TIMES,
    IGNORED_VALUES,
    MAX_COUNTER,
    MAX_ITEMS,
    MAX_SAMPLES,
    PICTURE_FAILURES,
    RESULT_STATUSES,
    STALE_REASONS,
    TIERS,
    USAGE_ROUTINGS,
    VERB_CODES,
    allowed_code,
    allowed_run,
    bounded_count,
    bounded_cost,
    bounded_timing,
    error_category,
    flag,
    project_action,
    project_call,
    project_step,
    row_time,
)


def _copy_flags(result: dict[str, object], row: dict[str, object], names: tuple[str, ...]) -> None:
    for name in names:
        value = flag(row.get(name))
        if value is not None:
            result[name] = value


def _copy_counts(result: dict[str, object], row: dict[str, object], names: tuple[str, ...]) -> None:
    for name in names:
        value = bounded_count(row.get(name))
        if value is not None:
            result[name] = value


def _session_status(row: dict[str, object], error: str | None) -> str:
    if row.get("stopped") is True:
        return "stopped"
    if row.get("refused") is True:
        return "refused"
    if error is not None:
        return "error"
    if row.get("finished") is True:
        return "finished"
    if row.get("waited") is True:
        return "waited"
    return "incomplete"


def _copy_actions(result: dict[str, object], row: dict[str, object]) -> None:
    raw = row.get("actions")
    if not isinstance(raw, list):
        return
    count = bounded_count(len(raw))
    if count is not None:
        result["step_count"] = count
    actions = []
    for entry in raw[:MAX_ITEMS]:
        action = project_action(entry)
        if action is not None:
            actions.append(action)
    result["actions"] = actions


def _add_call_totals(totals: dict[str, int], call: dict[str, object]) -> None:
    for name in ("picture_omitted", "cut"):
        if call.get(name) is True:
            totals[name] += 1
    for name in ("elements_dropped", "elements_sent"):
        value = call.get(name)
        if isinstance(value, int):
            totals[name] += value


def _copy_calls(result: dict[str, object], row: dict[str, object]) -> None:
    raw = row.get("brain_calls")
    if not isinstance(raw, list):
        return
    count = bounded_count(len(raw))
    if count is not None:
        result["call_count"] = count
    calls = []
    totals = {"picture_omitted": 0, "cut": 0, "elements_dropped": 0, "elements_sent": 0}
    for entry in raw[:MAX_ITEMS]:
        call = project_call(entry)
        if call is None:
            continue
        calls.append(call)
        _add_call_totals(totals, call)
    result["brain_calls"] = calls
    result["totals_partial"] = len(raw) > MAX_ITEMS or any(total > MAX_COUNTER for total in totals.values())
    for name, total in totals.items():
        result[name] = bounded_count(total)


def _copy_samples(result: dict[str, object], row: dict[str, object]) -> None:
    for name in ("picture_ms", "settle_ms"):
        raw = row.get(name)
        if not isinstance(raw, list):
            continue
        samples = []
        for value in raw[:MAX_SAMPLES]:
            number = bounded_timing(value)
            if number is not None:
                samples.append(number)
        result[name] = samples
        count = bounded_count(len(raw))
        if count is not None:
            result[f"{name}_count"] = count


def _copy_picture_failures(result: dict[str, object], row: dict[str, object]) -> None:
    raw = row.get("picture_failures")
    if not isinstance(raw, list):
        return
    codes = []
    for entry in raw[:MAX_SAMPLES]:
        code = allowed_code(entry, PICTURE_FAILURES)
        if code is not None:
            codes.append(code)
    result["picture_failures"] = codes


def _project_session(source: str, row: dict[str, object]) -> dict[str, object]:
    result: dict[str, object] = {"source": source, "time": row_time(source, row)}
    error = error_category(row.get("error"))
    if error is not None:
        result["error"] = error
    result["status"] = _session_status(row, error)
    _copy_flags(result, row, ("finished", "stopped", "refused", "waited", "early_done"))
    _copy_counts(result, row, (
        "no_effect_steps", "cloud_calls", "sent_again", "pictures", "judge_calls",
        "judge_fallbacks", "judge_objections", "judge_overruled", "stale_kept",
        "stale_dropped", "actions_at_fresh_replan",
    ))
    for name in ("ms_total", "judge_ms"):
        value = bounded_timing(row.get(name))
        if value is not None:
            result[name] = value
    first_action = bounded_timing(row.get("ms_to_first_action"), allow_negative=True)
    if first_action is not None:
        result["ms_to_first_action"] = first_action
    cost = bounded_cost(row.get("cost_usd"))
    if cost is not None:
        result["cost_usd"] = cost
    _copy_actions(result, row)
    _copy_calls(result, row)
    _copy_samples(result, row)
    _copy_picture_failures(result, row)
    return result


def _copy_steps(result: dict[str, object], row: dict[str, object]) -> None:
    raw = row.get("lines")
    if not isinstance(raw, list):
        raw = row.get("steps")
    if not isinstance(raw, list):
        return
    steps = []
    for entry in raw[:MAX_ITEMS]:
        step = project_step(entry)
        if step is not None:
            steps.append(step)
    result["steps"] = steps
    count = bounded_count(len(raw))
    if count is not None:
        result["step_count"] = count


def _copy_ignored(result: dict[str, object], row: dict[str, object]) -> None:
    if "ignored" in row:
        ignored = row.get("ignored")
        code = IGNORED_VALUES.get(ignored) if isinstance(ignored, str) else None
        result["ignored"] = code or "unknown"
    reason = row.get("reason")
    if reason:
        mapped = ADDRESSING_REASONS.get(reason) if isinstance(reason, str) else None
        result["reason"] = mapped or "unknown"


def _copy_deixis(result: dict[str, object], row: dict[str, object]) -> None:
    raw = row.get("deixis")
    if not isinstance(raw, dict):
        return
    deixis: dict[str, object] = {}
    resolved = bounded_count(raw.get("resolved"))
    if resolved is not None:
        deixis["resolved"] = resolved
    timing = allowed_code(raw.get("time"), DEIXIS_TIMES)
    if timing is not None:
        deixis["time"] = timing
    if deixis:
        result["deixis"] = deixis


def _project_decisions(source: str, row: dict[str, object]) -> dict[str, object]:
    result: dict[str, object] = {"source": source, "time": row_time(source, row)}
    for key, allowed in (("route", DECISION_ROUTES), ("intent", DECISION_INTENTS), ("mode", ADDRESSING_MODES)):
        code = allowed_code(row.get(key), allowed)
        if code is not None:
            result[key] = code
    _copy_flags(result, row, ("did", "local_did", "followup", "draft", "local_draft", "outcome"))
    _copy_counts(result, row, ("draft_calls",))
    _copy_steps(result, row)
    _copy_ignored(result, row)
    _copy_deixis(result, row)
    return result


def _project_usage(source: str, row: dict[str, object]) -> dict[str, object]:
    result: dict[str, object] = {"source": source, "time": row_time(source, row)}
    for key, allowed in (("routing", USAGE_ROUTINGS), ("tier", TIERS)):
        code = allowed_code(row.get(key), allowed)
        if code is not None:
            result[key] = code
    _copy_flags(result, row, ("picture", "cloud", "picture_omitted", "cut"))
    _copy_counts(result, row, (
        "prompt_tokens", "completion_tokens", "cached_tokens", "elements_sent", "elements_dropped",
    ))
    for name in ("ms_first_token", "ms_first_line", "ms_total"):
        value = bounded_timing(row.get(name))
        if value is not None:
            result[name] = value
    cost = bounded_cost(row.get("cost_usd"))
    if cost is not None:
        result["cost_usd"] = cost
    return result


def _project_debug(source: str, row: dict[str, object]) -> dict[str, object] | None:
    event = allowed_code(row.get("event"), DEBUG_EVENTS)
    if event is None:
        return None
    result: dict[str, object] = {"source": source, "time": row_time(source, row), "event": event}
    run = allowed_run(row.get("run"))
    if run is not None:
        result["run"] = run
    _copy_counts(result, row, ("turn", "step"))
    elapsed = bounded_timing(row.get("elapsed_ms"))
    if elapsed is not None:
        result["elapsed_ms"] = elapsed
    for key, allowed in (("verb", VERB_CODES), ("status", RESULT_STATUSES), ("reason", STALE_REASONS)):
        code = allowed_code(row.get(key), allowed)
        if code is not None:
            result[key] = code
    return result


_SOURCES: dict[str, Callable[[str, dict[str, object]], dict[str, object] | None]] = {
    "session": _project_session,
    "decisions": _project_decisions,
    "usage": _project_usage,
    "debug": _project_debug,
}


def project(source: str, row: dict[str, object]) -> dict[str, object] | None:
    """Project one untrusted log row into a safe, JSON-ready debug record."""
    if not isinstance(source, str):
        return None
    projector = _SOURCES.get(source)
    if projector is None or not isinstance(row, dict):
        return None
    return projector(source, row)
