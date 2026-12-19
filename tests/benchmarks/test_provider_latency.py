from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

from benchmark.provider_latency import (
    MAX_LINE_BYTES, UNKNOWN, TimingSummary, main, read_report, render_report, report_for_stream,
)

MODEL = "deepseek/deepseek-v4.1-flash-1214:nitro"


def _encoded(rows: list[dict[str, object]]) -> bytes:
    return b"".join(json.dumps(row).encode("utf-8") + b"\n" for row in rows)


def _row(**overrides: object) -> dict[str, object]:
    return {"provider": "openrouter", "model": MODEL, "ms_first_token": 10.0,
            "ms_first_line": 20.0, "ms_total": 30.0, **overrides}


def test_trusted_values_group_by_provider_model_routing_and_modality() -> None:
    rows = [
        _row(routing="latency", picture=True),
        _row(routing="nitro", picture=False),
        _row(routing="default", picture=False),
    ]

    report = report_for_stream(io.BytesIO(_encoded(rows)))

    keys = [(group.provider, group.model, group.routing, group.modality) for group in report.groups]
    assert keys == [
        ("openrouter", MODEL, "default", "text"),
        ("openrouter", MODEL, "latency", "picture"),
        ("openrouter", MODEL, "nitro", "text"),
    ]
    assert report.calls == 3


def test_unknown_strings_become_generic_values_and_are_never_printed() -> None:
    rows = [
        _row(provider="private-provider", model="private/user-model", routing="fast", picture="yes",
             lang="private-language", cost_usd=99.5),
        _row(model="private/user-model", routing="latency", picture=True),
    ]

    report = report_for_stream(io.BytesIO(_encoded(rows)))
    json_output = render_report(report, as_json=True)
    readable_output = render_report(report, as_json=False)
    grouped = {(group["provider"], group["model"], group["routing"], group["modality"])
               for group in json.loads(json_output)["groups"]}

    assert (UNKNOWN, UNKNOWN, UNKNOWN, UNKNOWN) in grouped
    assert ("openrouter", UNKNOWN, "latency", "picture") in grouped
    for forbidden in ("private-provider", "private/user-model", "private-language", "fast"):
        assert forbidden not in json_output
        assert forbidden not in readable_output


def test_historic_rows_do_not_guess_first_token_routing_or_modality() -> None:
    row = {"provider": "openrouter", "model": MODEL, "ms_first_line": 120.0, "ms_total": 300.0}

    report = report_for_stream(io.BytesIO(_encoded([row])))
    group = report.groups[0]

    assert group.routing == UNKNOWN
    assert group.modality == UNKNOWN
    assert group.ms_first_token == TimingSummary(0, None, None, 1, 0)
    assert group.ms_first_line == TimingSummary(1, 120.0, 120.0, 0, 0)
    assert group.ms_total == TimingSummary(1, 300.0, 300.0, 0, 0)
    assert group.no_first_line == 0


def test_first_line_is_never_substituted_from_first_action_or_total() -> None:
    rows = [
        _row(ms_first_line=None, ms_first_action=50.0, ms_total=90.0),
        {"provider": "openrouter", "model": MODEL, "ms_first_token": 15.0, "ms_first_action": 70.0,
         "ms_total": 120.0},
    ]

    report = report_for_stream(io.BytesIO(_encoded(rows)))
    group = report.groups[0]

    assert group.ms_first_line == TimingSummary(0, None, None, 2, 0)
    assert group.no_first_line == 2
    assert group.ms_total == TimingSummary(2, 105.0, 118.5, 0, 0)
    assert group.ms_first_token == TimingSummary(2, 12.5, 14.8, 0, 0)


def test_missing_and_invalid_timings_are_counted_separately() -> None:
    rows = [
        _row(ms_first_token=10.0, ms_first_line=20.0, ms_total=30.0),
        {"provider": "openrouter", "model": MODEL},
        _row(ms_first_token="10", ms_first_line=-1, ms_total=True),
        _row(ms_first_token=10**400, ms_first_line=float("nan"), ms_total=1e999),
    ]

    report = report_for_stream(io.BytesIO(_encoded(rows)))
    group = report.groups[0]

    assert group.calls == 4
    assert group.no_first_line == 1
    assert group.ms_first_token == TimingSummary(1, 10.0, 10.0, 1, 2)
    assert group.ms_first_line == TimingSummary(1, 20.0, 20.0, 1, 2)
    assert group.ms_total == TimingSummary(1, 30.0, 30.0, 1, 2)


def test_percentiles_are_linear_and_rounded_to_a_tenth() -> None:
    rows = [{"provider": "openrouter", "model": MODEL, "ms_total": value} for value in (30.0, 10.0, 20.0)]

    report = report_for_stream(io.BytesIO(_encoded(rows)))
    summary = report.groups[0].ms_total

    assert summary == TimingSummary(3, 20.0, 29.0, 0, 0)


def test_invalid_and_oversized_lines_are_counted_without_echoing_them() -> None:
    oversized = b"{" + b" " * MAX_LINE_BYTES + b"}\n"
    stream = io.BytesIO(
        _encoded([_row()])
        + b"not json\n"
        + b"[]\n"
        + b"\xff\n"
        + b'{"provider":1,"model":"x"}\n'
        + oversized
        + _encoded([_row(ms_total=40.0)])
    )

    report = report_for_stream(stream)
    output = render_report(report, as_json=True)

    assert (report.calls, report.invalid_lines) == (2, 5)
    assert report.groups[0].ms_total == TimingSummary(2, 35.0, 39.5, 0, 0)
    assert "not json" not in output
    assert "provider\":1" not in output


def test_many_rows_are_aggregated_without_row_level_output() -> None:
    rows = [_row(ms_total=12.5) for _ in range(5_000)]

    report = report_for_stream(io.BytesIO(_encoded(rows)))

    assert report.calls == 5_000
    assert report.groups[0].ms_total == TimingSummary(5_000, 12.5, 12.5, 0, 0)


def test_report_contains_only_timing_and_count_fields(tmp_path: Path) -> None:
    path = tmp_path / "usage.jsonl"
    path.write_bytes(_encoded([_row(lang="es", prompt_tokens=99, completion_tokens=12, cost_usd=1.25)]))

    report = read_report(str(path))
    document = json.loads(render_report(report, as_json=True))

    assert set(document) == {"calls", "invalid_lines", "groups"}
    assert set(document["groups"][0]) == {
        "provider", "model", "routing", "modality", "calls", "no_first_line",
        "ms_first_token", "ms_first_line", "ms_total",
    }
    assert set(document["groups"][0]["ms_total"]) == {"count", "p50_ms", "p95_ms", "missing", "invalid"}


def test_cli_prints_json_and_readable_reports_for_the_explicit_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    path = tmp_path / "usage.jsonl"
    path.write_bytes(_encoded([_row(routing="latency", picture=True)]) + b"bad\n")

    status = main([str(path), "--json"])
    json_output = capsys.readouterr().out
    readable_status = main([str(path)])
    readable_output = capsys.readouterr().out

    document = json.loads(json_output)
    assert status == 0 and readable_status == 0
    assert document["calls"] == 1 and document["invalid_lines"] == 1
    assert "calls: 1" in readable_output and "invalid lines: 1" in readable_output
    assert "ms_first_token" in readable_output and "p50 ms" in readable_output


def test_cli_requires_an_explicit_readable_file(tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="2"):
        main([])

    with pytest.raises(SystemExit, match="cannot read usage log"):
        main([str(tmp_path / "missing.jsonl")])

    with pytest.raises(SystemExit, match="cannot read usage log"):
        main([str(tmp_path)])
