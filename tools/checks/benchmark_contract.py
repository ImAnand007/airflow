from __future__ import annotations

import argparse
import json
import math
import re
import statistics
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

REQUIRED_FILES = ("frames.json", "quick.json", "cloud.json", "local.json",
                  "routing_latency.json", "long_routing.json")
FRAME_CASE_KEYS = ("name", "scale", "element_frame", "image_width", "image_height", "picture_width",
                   "picture_height", "size_bytes", "digest", "median_ms", "p95_ms", "runs_ms")
QUICK_RESULT_KEYS = ("id", "lang", "family", "ok", "failure", "expected", "actual", "follow",
                     "expected_follow", "early_conflict", "ms_done")
SCORE_KEYS = ("id", "lang", "family", "ok", "failure", "checks", "turns", "steps", "confirmations",
              "extra_confirmations", "no_effect_steps", "ms_first_action", "ms_done", "task_route", "engine")
LATENCY_SUMMARY_KEYS = ("first_ms", "count", "p50_ms", "p95_ms", "p99_ms")
LONG_ROUTING_KEYS = ("tasks", "repeats", "count", "p50_ms", "p95_ms", "p99_ms", "mean_ms", "digest")
DIGEST_PATTERN = re.compile(r"^[0-9a-f]{64}$")
FRAME_P95_FRACTION = 0.95
STATISTIC_TOLERANCE_MS = 0.002

class ContractFailure(Exception):
    pass

def _mapping(value: object, label: str) -> dict[str, object]:
    if not isinstance(value, dict) or not all(isinstance(key, str) for key in value):
        raise ContractFailure(f"{label} must be a string-keyed object")
    return value

def _sequence(value: object, label: str) -> list[object]:
    if not isinstance(value, list):
        raise ContractFailure(f"{label} must be a list")
    return value

def _require_keys(value: dict[str, object], keys: tuple[str, ...], label: str) -> None:
    if set(value) != set(keys):
        missing = sorted(set(keys) - set(value))
        unexpected = sorted(set(value) - set(keys))
        raise ContractFailure(f"{label} keys differ: missing {missing}, unexpected {unexpected}")

def _text(value: object, label: str, allow_empty: bool = False) -> str:
    if not isinstance(value, str) or (not allow_empty and not value.strip()):
        kind = "string" if allow_empty else "nonempty string"
        raise ContractFailure(f"{label} must be a {kind}")
    return value

def _boolean(value: object, label: str) -> bool:
    if not isinstance(value, bool):
        raise ContractFailure(f"{label} must be a boolean")
    return value

def _integer(value: object, label: str, minimum: int | None = None) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ContractFailure(f"{label} must be an integer")
    if minimum is not None and value < minimum:
        raise ContractFailure(f"{label} must be at least {minimum}")
    return value

def _number(value: object, label: str, minimum: float | None = None) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ContractFailure(f"{label} must be a number")
    number = float(value)
    if not math.isfinite(number):
        raise ContractFailure(f"{label} must be finite")
    if minimum is not None and number < minimum:
        raise ContractFailure(f"{label} must be at least {minimum}")
    return number

def _digest(value: object, label: str) -> None:
    if not DIGEST_PATTERN.fullmatch(_text(value, label)):
        raise ContractFailure(f"{label} must be a lowercase SHA-256 hex digest")

def _validate_frame_case(raw_case: object, label: str, measured_runs: int) -> str:
    case = _mapping(raw_case, label)
    _require_keys(case, FRAME_CASE_KEYS, label)
    name = _text(case["name"], f"{label}.name")
    _integer(case["scale"], f"{label}.scale", 1)
    frame = _sequence(case["element_frame"], f"{label}.element_frame")
    if len(frame) != 4:
        raise ContractFailure(f"{label}.element_frame must have four coordinates")
    for index, coordinate in enumerate(frame):
        _number(coordinate, f"{label}.element_frame[{index}]")
    for key in ("image_width", "image_height", "picture_width", "picture_height", "size_bytes"):
        _integer(case[key], f"{label}.{key}", 1)
    _digest(case["digest"], f"{label}.digest")
    runs = _sequence(case["runs_ms"], f"{label}.runs_ms")
    if len(runs) != measured_runs:
        raise ContractFailure(f"{label}.runs_ms must have {measured_runs} entries")
    timings = [_number(value, f"{label}.runs_ms[{index}]", 0) for index, value in enumerate(runs)]
    median_ms = _number(case["median_ms"], f"{label}.median_ms", 0)
    p95_ms = _number(case["p95_ms"], f"{label}.p95_ms", 0)
    expected_median = round(statistics.median(timings), 3)
    expected_p95 = round(sorted(timings)[math.ceil(FRAME_P95_FRACTION * len(timings)) - 1], 3)
    if abs(median_ms - expected_median) > STATISTIC_TOLERANCE_MS:
        raise ContractFailure(f"{label}.median_ms does not match runs_ms")
    if abs(p95_ms - expected_p95) > STATISTIC_TOLERANCE_MS:
        raise ContractFailure(f"{label}.p95_ms does not match runs_ms")
    return name

def _validate_frames(document: object) -> None:
    frames = _mapping(document, "frames")
    _require_keys(frames, ("warm_up_runs", "measured_runs", "cases"), "frames")
    _integer(frames["warm_up_runs"], "frames.warm_up_runs", 0)
    measured_runs = _integer(frames["measured_runs"], "frames.measured_runs", 1)
    cases = _sequence(frames["cases"], "frames.cases")
    if not cases:
        raise ContractFailure("frames.cases must not be empty")
    names: set[str] = set()
    for index, raw_case in enumerate(cases):
        name = _validate_frame_case(raw_case, f"frames.cases[{index}]", measured_runs)
        if name in names:
            raise ContractFailure(f"frames case name repeated: {name}")
        names.add(name)

def _validate_latency_summary(raw_summary: object, label: str, is_first_required: bool) -> int:
    summary = _mapping(raw_summary, label)
    _require_keys(summary, LATENCY_SUMMARY_KEYS, label)
    count = _integer(summary["count"], f"{label}.count", 0)
    first_ms = summary["first_ms"]
    if first_ms is None:
        if is_first_required or count != 0:
            raise ContractFailure(f"{label}.first_ms must be present")
    else:
        _number(first_ms, f"{label}.first_ms", 0)
    values = [summary[key] for key in ("p50_ms", "p95_ms", "p99_ms")]
    if count == 0:
        if any(value is not None for value in values):
            raise ContractFailure(f"{label} percentiles must be null when count is zero")
        return count
    if any(value is None for value in values):
        raise ContractFailure(f"{label} percentiles must be present when count is positive")
    percentiles = [_number(value, f"{label}.{name}", 0)
                   for name, value in zip(("p50_ms", "p95_ms", "p99_ms"), values)]
    if percentiles != sorted(percentiles):
        raise ContractFailure(f"{label} percentiles must be nondecreasing")
    return count

def _validate_routing_latency(document: object) -> None:
    report = _mapping(document, "routing_latency")
    _require_keys(report, ("tasks", "repeats", "complete", "partial"), "routing_latency")
    tasks = _integer(report["tasks"], "routing_latency.tasks", 1)
    repeats = _integer(report["repeats"], "routing_latency.repeats", 1)
    complete_count = _validate_latency_summary(report["complete"], "routing_latency.complete", True)
    if complete_count != tasks * repeats - 1:
        raise ContractFailure("routing_latency.complete.count does not match tasks and repeats")
    _validate_latency_summary(report["partial"], "routing_latency.partial", False)

def _validate_long_routing(document: object) -> None:
    report = _mapping(document, "long_routing")
    _require_keys(report, LONG_ROUTING_KEYS, "long_routing")
    tasks = _integer(report["tasks"], "long_routing.tasks", 1)
    repeats = _integer(report["repeats"], "long_routing.repeats", 1)
    if _integer(report["count"], "long_routing.count", 1) != tasks * repeats:
        raise ContractFailure("long_routing.count does not match tasks and repeats")
    p50_ms = _number(report["p50_ms"], "long_routing.p50_ms", 0)
    p95_ms = _number(report["p95_ms"], "long_routing.p95_ms", 0)
    p99_ms = _number(report["p99_ms"], "long_routing.p99_ms", 0)
    _number(report["mean_ms"], "long_routing.mean_ms", 0)
    if not p50_ms <= p95_ms <= p99_ms:
        raise ContractFailure("long_routing percentiles must be nondecreasing")
    _digest(report["digest"], "long_routing.digest")

def _validate_quick_result(raw_task: object, label: str) -> tuple[str, str]:
    task = _mapping(raw_task, label)
    _require_keys(task, QUICK_RESULT_KEYS, label)
    identifier = _text(task["id"], f"{label}.id")
    language = _text(task["lang"], f"{label}.lang")
    family = _text(task["family"], f"{label}.family")
    passed = _boolean(task["ok"], f"{label}.ok")
    failure = _text(task["failure"], f"{label}.failure", True)
    expected = _text(task["expected"], f"{label}.expected")
    actual = _text(task["actual"], f"{label}.actual")
    follow = _integer(task["follow"], f"{label}.follow")
    expected_follow = _integer(task["expected_follow"], f"{label}.expected_follow")
    early_conflict = _boolean(task["early_conflict"], f"{label}.early_conflict")
    _number(task["ms_done"], f"{label}.ms_done", 0)
    if passed != (failure == ""):
        raise ContractFailure(f"{label} ok must agree with failure")
    if early_conflict:
        raise ContractFailure(f"{label} has an early_conflict regression for {language}:{identifier} ({family})")
    if passed and (actual != expected or follow != expected_follow):
        raise ContractFailure(f"{label} passed with a mismatched expected outcome")
    return language, identifier

def _validate_quick(document: object) -> None:
    quick = _mapping(document, "quick")
    _require_keys(quick, ("mode", "tasks"), "quick")
    if _text(quick["mode"], "quick.mode") != "quick":
        raise ContractFailure("quick.mode must be quick")
    tasks = _sequence(quick["tasks"], "quick.tasks")
    if not tasks:
        raise ContractFailure("quick.tasks must not be empty")
    keys: set[tuple[str, str]] = set()
    for index, raw_task in enumerate(tasks):
        key = _validate_quick_result(raw_task, f"quick.tasks[{index}]")
        if key in keys:
            raise ContractFailure(f"quick task repeated: {key[0]}:{key[1]}")
        keys.add(key)

def _validate_score(raw_task: object, label: str, expected_engine: str) -> tuple[tuple[str, str], bool]:
    task = _mapping(raw_task, label)
    _require_keys(task, SCORE_KEYS, label)
    identifier = _text(task["id"], f"{label}.id")
    language = _text(task["lang"], f"{label}.lang")
    _text(task["family"], f"{label}.family")
    passed = _boolean(task["ok"], f"{label}.ok")
    failure = _text(task["failure"], f"{label}.failure", True)
    checks = _mapping(task["checks"], f"{label}.checks")
    if not checks:
        raise ContractFailure(f"{label}.checks must not be empty")
    for key, value in checks.items():
        _boolean(value, f"{label}.checks[{key!r}]")
    _integer(task["turns"], f"{label}.turns", 0)
    _integer(task["steps"], f"{label}.steps", 0)
    confirmations = _integer(task["confirmations"], f"{label}.confirmations", 0)
    if _integer(task["extra_confirmations"], f"{label}.extra_confirmations", 0) > confirmations:
        raise ContractFailure(f"{label}.extra_confirmations exceeds confirmations")
    _integer(task["no_effect_steps"], f"{label}.no_effect_steps", 0)
    if task["ms_first_action"] is not None:
        _number(task["ms_first_action"], f"{label}.ms_first_action", 0)
    _number(task["ms_done"], f"{label}.ms_done", 0)
    _boolean(task["task_route"], f"{label}.task_route")
    if _text(task["engine"], f"{label}.engine") != expected_engine:
        raise ContractFailure(f"{label}.engine must be {expected_engine}")
    if passed != (failure == ""):
        raise ContractFailure(f"{label} ok must agree with failure")
    return (language, identifier), passed

def _validate_scripted(document: object, engine: str, require_all_passed: bool) -> set[tuple[str, str]]:
    scripted = _mapping(document, engine)
    _require_keys(scripted, ("mode", "tasks"), engine)
    if engine not in _text(scripted["mode"], f"{engine}.mode"):
        raise ContractFailure(f"{engine}.mode does not name {engine}")
    tasks = _sequence(scripted["tasks"], f"{engine}.tasks")
    if not tasks:
        raise ContractFailure(f"{engine}.tasks must not be empty")
    keys: set[tuple[str, str]] = set()
    for index, raw_task in enumerate(tasks):
        key, passed = _validate_score(raw_task, f"{engine}.tasks[{index}]", engine)
        if key in keys:
            raise ContractFailure(f"{engine} task repeated: {key[0]}:{key[1]}")
        if require_all_passed and not passed:
            raise ContractFailure(f"{engine} task failed: {key[0]}:{key[1]}")
        keys.add(key)
    return keys

def _load_json(path: Path) -> object:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ContractFailure(f"invalid JSON: {error}") from error

def validate_outputs(directory: Path) -> list[str]:
    """Return every benchmark output contract finding in file order."""
    findings: list[str] = []
    documents: dict[str, object] = {}
    for name in REQUIRED_FILES:
        try:
            documents[name] = _load_json(directory / name)
        except ContractFailure as error:
            findings.append(f"{name}: {error}")
    validators: dict[str, Callable[[object], object]] = {
        "frames.json": _validate_frames,
        "quick.json": _validate_quick,
        "cloud.json": lambda document: _validate_scripted(document, "cloud", True),
        "local.json": lambda document: _validate_scripted(document, "local", False),
        "routing_latency.json": _validate_routing_latency,
        "long_routing.json": _validate_long_routing,
    }
    results: dict[str, object] = {}
    for name, validator in validators.items():
        if name not in documents:
            continue
        try:
            results[name] = validator(documents[name])
        except ContractFailure as error:
            findings.append(f"{name}: {error}")
    if "cloud.json" in results and "local.json" in results:
        if results["cloud.json"] != results["local.json"]:
            findings.append("cloud.json/local.json: scripted task sets differ")
    return findings

def main(argv: Sequence[str] | None = None) -> int:
    """Verify benchmark outputs in a directory and return the exit code."""
    parser = argparse.ArgumentParser(description="Check the offline performance benchmark outputs.")
    parser.add_argument("directory", nargs="?", type=Path, default=Path("benchmark/out"))
    options = parser.parse_args(argv)
    findings = validate_outputs(options.directory)
    for finding in findings:
        print(finding, file=sys.stderr)
    return 1 if findings else 0

if __name__ == "__main__":
    raise SystemExit(main())
