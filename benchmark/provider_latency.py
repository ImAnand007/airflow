from __future__ import annotations

import argparse
import json
import math
from array import array
from collections.abc import Iterator
from dataclasses import asdict, dataclass
from typing import BinaryIO

from benchmark.paired import percentile
from runtime.intelligence.policy import MODELS

UNKNOWN = "unknown"
ROUTING_VALUES = frozenset({"latency", "nitro", "default"})
PERCENTILES = (50.0, 95.0)
MAX_LINE_BYTES = 1_048_576
TIMING_FIELDS = ("ms_first_token", "ms_first_line", "ms_total")
PROVIDER_MODELS = {"openrouter": frozenset(MODELS["key"]), "gemini": frozenset(MODELS["gemini"]),
                   "vercel": frozenset(MODELS["vercel"]), "local": frozenset({"local"}),
                   "claude": frozenset({"sonnet"}), "chatgpt": frozenset({"gpt-reserve"})}


@dataclass(frozen=True)
class TimingSummary:
    count: int
    p50_ms: float | None
    p95_ms: float | None
    missing: int
    invalid: int


@dataclass(frozen=True)
class GroupSummary:
    provider: str
    model: str
    routing: str
    modality: str
    calls: int
    no_first_line: int
    ms_first_token: TimingSummary
    ms_first_line: TimingSummary
    ms_total: TimingSummary


@dataclass(frozen=True)
class LatencyReport:
    calls: int
    invalid_lines: int
    groups: tuple[GroupSummary, ...]


class _GroupTotals:
    def __init__(self) -> None:
        self.calls = 0
        self.no_first_line = 0
        self.values: dict[str, array] = {field: array("d") for field in TIMING_FIELDS}
        self.missing: dict[str, int] = {field: 0 for field in TIMING_FIELDS}
        self.invalid: dict[str, int] = {field: 0 for field in TIMING_FIELDS}

    def add(self, row: dict[str, object]) -> None:
        self.calls += 1
        for field in TIMING_FIELDS:
            self._record(field, row.get(field))

    def _record(self, field: str, raw_value: object) -> None:
        if raw_value is None:
            self.missing[field] += 1
            self.no_first_line += int(field == "ms_first_line")
            return
        if isinstance(raw_value, bool) or not isinstance(raw_value, (int, float)):
            self.invalid[field] += 1
            return
        try:
            number = float(raw_value)
        except OverflowError:
            number = math.nan
        if not math.isfinite(number) or number < 0:
            self.invalid[field] += 1
            return
        self.values[field].append(number)


def _group_key(row: dict[str, object]) -> tuple[str, str, str, str]:
    provider_name = row.get("provider")
    if not isinstance(provider_name, str) or provider_name not in PROVIDER_MODELS:
        provider, model = UNKNOWN, UNKNOWN
    else:
        model_name = row.get("model")
        allowed_models = PROVIDER_MODELS[provider_name]
        provider = provider_name
        model = model_name if isinstance(model_name, str) and model_name in allowed_models else UNKNOWN

    routing_name = row.get("routing")
    routing = routing_name if isinstance(routing_name, str) and routing_name in ROUTING_VALUES else UNKNOWN
    picture = row.get("picture")
    modality = ("picture" if picture else "text") if isinstance(picture, bool) else UNKNOWN
    return provider, model, routing, modality


def _bounded_lines(stream: BinaryIO) -> Iterator[bytes | None]:
    while line := stream.readline(MAX_LINE_BYTES + 1):
        if len(line) <= MAX_LINE_BYTES:
            yield line
            continue
        while line and not line.endswith(b"\n"):
            line = stream.readline(MAX_LINE_BYTES + 1)
        yield None


def _decode_line(raw_line: bytes) -> dict[str, object] | None:
    try:
        document: object = json.loads(raw_line.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        return None
    if not isinstance(document, dict):
        return None
    if not isinstance(document.get("provider"), str) or not isinstance(document.get("model"), str):
        return None
    return document


def _timing_summary(totals: _GroupTotals, field: str) -> TimingSummary:
    values = totals.values[field]
    return TimingSummary(
        count=len(values),
        p50_ms=percentile(values, PERCENTILES[0]),
        p95_ms=percentile(values, PERCENTILES[1]),
        missing=totals.missing[field],
        invalid=totals.invalid[field],
    )


def report_for_stream(stream: BinaryIO) -> LatencyReport:
    """Build a latency report from bounded JSON lines without keeping raw rows."""
    groups: dict[tuple[str, str, str, str], _GroupTotals] = {}
    calls = 0
    invalid_lines = 0
    for raw_line in _bounded_lines(stream):
        row = None if raw_line is None else _decode_line(raw_line)
        if row is None:
            invalid_lines += 1
            continue
        key = _group_key(row)
        groups.setdefault(key, _GroupTotals()).add(row)
        calls += 1
    summaries = tuple(
        GroupSummary(*key, calls=totals.calls, no_first_line=totals.no_first_line,
                     ms_first_token=_timing_summary(totals, "ms_first_token"),
                     ms_first_line=_timing_summary(totals, "ms_first_line"),
                     ms_total=_timing_summary(totals, "ms_total"))
        for key, totals in sorted(groups.items())
    )
    return LatencyReport(calls, invalid_lines, summaries)


def read_report(path: str) -> LatencyReport:
    """Read an explicitly named usage log file."""
    with open(path, "rb") as stream:
        return report_for_stream(stream)


def render_report(report: LatencyReport, as_json: bool) -> str:
    """Render a latency report as JSON or as a readable table."""
    if as_json:
        return json.dumps(asdict(report), ensure_ascii=False)
    lines = [f"calls: {report.calls}", f"invalid lines: {report.invalid_lines}"]
    if not report.groups:
        return "\n".join(lines)
    lines.append("provider | model | routing | modality | calls | no first line | metric | "
                 "count | missing | invalid | p50 ms | p95 ms")
    for group in report.groups:
        for field in TIMING_FIELDS:
            summary = getattr(group, field)
            p50 = "-" if summary.p50_ms is None else f"{summary.p50_ms:.1f}"
            p95 = "-" if summary.p95_ms is None else f"{summary.p95_ms:.1f}"
            lines.append(f"{group.provider} | {group.model} | {group.routing} | {group.modality} | "
                         f"{group.calls} | {group.no_first_line} | {field} | {summary.count} | "
                         f"{summary.missing} | {summary.invalid} | {p50} | {p95}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    """Print the offline provider latency report for the given usage log."""
    parser = argparse.ArgumentParser(prog="python -m benchmark.provider_latency",
                                     description="Summarize planner timing and counts from an explicit usage log.")
    parser.add_argument("file", help="path to the usage JSON lines file")
    parser.add_argument("--json", action="store_true", help="print the report as JSON")
    options = parser.parse_args(argv)
    try:
        report = read_report(options.file)
    except OSError:
        raise SystemExit("provider_latency: cannot read usage log") from None
    print(render_report(report, options.json))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
