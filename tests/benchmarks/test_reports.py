import json
from pathlib import Path

import pytest

from benchmark import routing


def _routing_row(identifier: str, ok: bool = True, latency: float = 100.0) -> dict[str, object]:
    return {"id": identifier, "ok": ok, "ms_first_action": latency, "cost_usd": 0.25,
            "cloud_calls": 0, "tags": ["web"], "setup_failed": 0}


def _routing_report(path: Path, language: str, rows: list[dict[str, object]]) -> str:
    path.write_text(json.dumps({"lang": language, "tasks": rows}), encoding="utf-8")
    return str(path)


def _bilingual_series(folder: Path, name: str, runs: list[list[dict[str, object]]]) -> list[str]:
    paths = []
    for repeat, rows in enumerate(runs, start=1):
        for language in ("es", "en"):
            path = folder / f"{name}.{language}.{repeat}.json"
            paths.append(_routing_report(path, language, [dict(row) for row in rows]))
    return paths


def test_routing_summary_counts_failed_run_cost_and_pooled_latency() -> None:
    rows = [
        routing.TaskRow("a", True, 100.0, 0.25, 2, ("web",), False),
        routing.TaskRow("a", False, 140.0, 0.25, 1, ("web",), False),
        routing.TaskRow("b", True, 120.0, 0.25, 0, ("web",), False),
        routing.TaskRow("b", True, 120.0, 0.25, 0, ("web",), False),
        routing.TaskRow("c", False, 999.0, None, None, ("web",), True),
    ]

    summary = routing.summarize_rows(rows)

    assert summary.scored_runs == 4 and summary.setup_failures == 1
    assert summary.successes == 3
    assert summary.cost_per_success == pytest.approx(1.0 / 3)
    assert summary.latency_p50 == 120.0 and summary.latency_p90 == 134.0
    assert summary.cloud_calls == 3


def test_routing_summary_never_treats_missing_measurements_as_zero() -> None:
    missing = routing.summarize_rows([routing.TaskRow("a", True, 100.0, None, None, ("web",), False)])
    no_success = routing.summarize_rows([routing.TaskRow("a", False, 100.0, 0.25, 1, ("web",), False)])

    assert missing.total_cost_usd is None and missing.cost_per_success is None
    assert missing.cloud_calls is None
    assert no_success.total_cost_usd == pytest.approx(0.25)
    assert no_success.cost_per_success is None


def test_routing_read_report_keeps_missing_metrics_unknown(tmp_path: Path) -> None:
    path = tmp_path / "report.json"
    path.write_text(json.dumps({"lang": "en", "tasks": [{"id": "a", "ok": False}]}), encoding="utf-8")

    report = routing.read_report(str(path))

    row = report.rows[0]
    assert report.language == "en"
    assert (row.latency_ms, row.cost_usd, row.cloud_calls) == (None, None, None)


def test_routing_read_report_rejects_invalid_json(tmp_path: Path) -> None:
    path = tmp_path / "broken.json"
    path.write_text("{not json", encoding="utf-8")

    with pytest.raises(ValueError, match="invalid JSON"):
        routing.read_report(str(path))


@pytest.mark.parametrize("document", [
    [],
    {"lang": "fr", "tasks": [{"id": "a", "ok": True}]},
    {"lang": "es", "results": []},
    {"lang": "es", "tasks": []},
    {"lang": "es", "tasks": [{"not": "a row"}]},
    {"lang": "es", "tasks": [{"id": "a", "ok": True}, {"id": "a", "ok": True}]},
    {"lang": "es", "tasks": [{"id": "a", "ok": "yes"}]},
    {"lang": "es", "tasks": [{"id": "a", "ok": True, "lang": "en"}]},
    {"lang": "es", "tasks": [{"id": "a", "ok": True, "cost_usd": "free"}]},
    {"lang": "es", "tasks": [{"id": "a", "ok": True, "cost_usd": -1}]},
    {"lang": "es", "tasks": [{"id": "a", "ok": True, "cloud_calls": True}]},
    {"lang": "es", "tasks": [{"id": "a", "ok": True, "tags": "web"}]},
    {"lang": "es", "tasks": [{"id": "a", "ok": True, "setup_failed": 2}]},
])
def test_routing_read_report_rejects_malformed_documents(tmp_path: Path, document: object) -> None:
    path = tmp_path / "bad.json"
    path.write_text(json.dumps(document), encoding="utf-8")

    with pytest.raises(ValueError):
        routing.read_report(str(path))


def _metric_series(folder: Path, name: str) -> list[str]:
    runs = [
        [_routing_row("a", True, 100.0) | {"cloud_calls": 1},
         _routing_row("b", False, 140.0) | {"tags": ["files"]}],
        [_routing_row("a", True, 120.0) | {"cloud_calls": 1},
         _routing_row("b", False, 160.0) | {"tags": ["files"]}],
    ]
    if name == "smart":
        runs = [
            [_routing_row("a", False, 90.0) | {"cost_usd": 0.5, "cloud_calls": 2},
             _routing_row("b", True, 130.0) | {"cost_usd": 0.5, "cloud_calls": 1, "tags": ["files"]}],
            [_routing_row("a", False, 90.0) | {"cost_usd": 0.5, "cloud_calls": 2},
             _routing_row("b", True, 130.0) | {"cost_usd": 0.5, "cloud_calls": 1, "tags": ["files"]}],
        ]
    runs[0][0]["transcript"] = "do not print this private sentence"
    return _bilingual_series(folder, name, runs)


def test_routing_cli_reports_metrics_kinds_and_paired_baseline(tmp_path: Path,
                                                               capsys: pytest.CaptureFixture[str]) -> None:
    rules = _metric_series(tmp_path, "rules")
    smart = _metric_series(tmp_path, "smart")

    assert routing.main(["--configuration", "rules", *rules, "--configuration", "smart", *smart]) == 0
    text = capsys.readouterr().out

    assert "tasks: 2 shared by 2 configurations in Spanish and English, 2 repeats per language" in text
    assert "| rules | 0.500 (4/8) | 130 | 160 | $2.0000 | $0.5000 | 4 | 0 |" in text
    assert "| smart | 0.500 (4/8) | 110 | 130 | $4.0000 | $1.0000 | 12 | 0 |" in text
    assert "| rules | web | 1.000 (4/4) | 110 | 120 | $1.0000 | $0.2500 | 4 | 0 |" in text
    assert "| rules | files | 0.000 (0/4) | 150 | 160 | $1.0000 | - | 0 | 0 |" in text
    assert "| smart vs rules | 2 | 2 | 0 | 0 |" in text
    assert "do not print this private sentence" not in text


def test_routing_cli_uses_the_requested_baseline(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    rules = _metric_series(tmp_path, "rules")
    smart = _metric_series(tmp_path, "smart")

    routing.main(["--configuration", "rules", *rules, "--configuration", "smart", *smart,
                  "--baseline", "smart"])

    text = capsys.readouterr().out
    assert "baseline: smart" in text
    assert "| rules vs smart | 2 | 2 | 0 | 0 |" in text


def test_routing_cli_marks_missing_cost_unknown(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    runs = [
        [_routing_row("a") | {"cost_usd": None}],
        [_routing_row("a") | {"cost_usd": None}],
    ]
    rules = _bilingual_series(tmp_path, "rules", runs)
    smart = _bilingual_series(tmp_path, "smart", runs)

    routing.main(["--configuration", "rules", *rules, "--configuration", "smart", *smart])

    text = capsys.readouterr().out
    assert "| rules | 1.000 (4/4) | 100 | 100 | - | - | 0 | 0 |" in text
    assert "unknown cost in at least one scored run: rules, smart" in text
    assert "$0.0000" not in text


def test_routing_cli_rejects_duplicate_names(tmp_path: Path) -> None:
    runs = [[_routing_row("a")]] * 2
    rules = _bilingual_series(tmp_path, "rules", runs)
    smart = _bilingual_series(tmp_path, "smart", runs)

    with pytest.raises(SystemExit, match="unique"):
        routing.main(["--configuration", "same", *rules, "--configuration", "same", *smart])


def test_routing_cli_rejects_duplicate_files(tmp_path: Path) -> None:
    runs = [[_routing_row("a")]] * 2
    rules = _bilingual_series(tmp_path, "rules", runs)
    smart = _bilingual_series(tmp_path, "smart", runs)

    with pytest.raises(SystemExit, match="distinct"):
        routing.main(["--configuration", "rules", rules[0], rules[0], rules[1],
                      "--configuration", "smart", *smart])


def test_routing_cli_rejects_reused_files(tmp_path: Path) -> None:
    runs = [[_routing_row("a")]] * 2
    rules = _bilingual_series(tmp_path, "rules", runs)
    smart = _bilingual_series(tmp_path, "smart", runs)

    with pytest.raises(SystemExit, match="already used"):
        routing.main(["--configuration", "rules", *rules,
                      "--configuration", "smart", rules[0], *smart[1:]])


def test_routing_cli_rejects_different_tasks(tmp_path: Path) -> None:
    runs = [[_routing_row("a")]] * 2
    rules = _bilingual_series(tmp_path, "rules", runs)
    extra = _bilingual_series(tmp_path, "extra", [[_routing_row("a"), _routing_row("b")]] * 2)

    with pytest.raises(SystemExit, match="same tasks"):
        routing.main(["--configuration", "rules", *rules, "--configuration", "extra", *extra])


def test_routing_cli_rejects_unmatched_runs(tmp_path: Path) -> None:
    runs = [[_routing_row("a")]] * 2
    rules = _bilingual_series(tmp_path, "rules", runs)
    smart = _bilingual_series(tmp_path, "smart", runs)

    with pytest.raises(SystemExit, match="matched runs per language"):
        routing.main(["--configuration", "rules", rules[0], rules[1], rules[2],
                      "--configuration", "smart", *smart])


def test_routing_cli_rejects_a_malformed_report(tmp_path: Path) -> None:
    rules = _bilingual_series(tmp_path, "rules", [[_routing_row("a")], [_routing_row("a")]])
    smart = _bilingual_series(tmp_path, "smart", [[_routing_row("a")], [_routing_row("a")]])
    broken = tmp_path / "broken.json"
    broken.write_text("not json", encoding="utf-8")

    with pytest.raises(SystemExit, match="invalid JSON"):
        routing.main(["--configuration", "rules", *rules, "--configuration", "smart",
                      str(broken), *smart[1:]])


@pytest.mark.parametrize("change", [
    {"tags": ["slider", "slider"]}, {"cost_usd": 10 ** 500}, {"ms_first_action": 10 ** 500},
])
def test_invalid_rows_cannot_distort_the_report(tmp_path: Path, change: dict[str, object]) -> None:
    path = _routing_report(tmp_path / "run.json", "es", [_routing_row("a") | change])

    with pytest.raises(ValueError):
        routing.read_report(path)


def test_failed_setup_is_not_reported_as_unknown_scored_spending(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    runs = [[_routing_row("a") | {"setup_failed": 1, "ok": False}]] * 2
    first = _bilingual_series(tmp_path, "first", runs)
    second = _bilingual_series(tmp_path, "second", runs)

    routing.main(["--configuration", "first", *first, "--configuration", "second", *second])

    assert "unknown cost" not in capsys.readouterr().out


def test_saved_strategy_must_match_the_group_name(tmp_path: Path) -> None:
    runs = [[_routing_row("a")]] * 2
    first = _bilingual_series(tmp_path, "flash", runs)
    second = _bilingual_series(tmp_path, "terra", runs)
    path = Path(second[0])
    path.write_text(json.dumps(json.loads(path.read_text()) | {"routing": "flash"}))

    with pytest.raises(SystemExit, match="strategy"):
        routing.main(["--configuration", "flash", *first, "--configuration", "terra", *second])
