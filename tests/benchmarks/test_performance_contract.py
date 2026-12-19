import json
import subprocess
import sys
from pathlib import Path

import yaml

WORKFLOW = Path(__file__).resolve().parents[2] / ".github/workflows/performance.yml"
SUMMARY_HEADER = "python3 - <<'PY' >> \"$GITHUB_STEP_SUMMARY\""


def _workflow() -> dict:
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


def _run_scripts() -> dict[str, str]:
    steps = _workflow()["jobs"]["performance"]["steps"]

    return {step["name"]: step["run"] for step in steps if "run" in step}


def _summary_script() -> str:
    body = _run_scripts()["Summarize performance"].split(SUMMARY_HEADER, 1)[1]

    return body.lstrip("\n").split("\nPY", 1)[0]


def _write_json(path: Path, document: object) -> None:
    path.write_text(json.dumps(document), encoding="utf-8")


def _write_outputs(directory: Path) -> None:
    out = directory / "benchmark" / "out"
    out.mkdir(parents=True)
    _write_json(out / "frames.json", {
        "measured_runs": 5,
        "warm_up_runs": 1,
        "cases": [{"name": "frame-case", "median_ms": 1.5, "p95_ms": 2.5, "size_bytes": 100}],
    })
    _write_json(out / "quick.json", {"tasks": [
        {"id": "q-1", "family": "search", "ok": True, "failure": "", "ms_done": 2.0, "early_conflict": False},
        {"id": "q-2", "family": "math", "ok": False, "failure": "wrong-action", "ms_done": 4.0,
         "early_conflict": True},
        {"id": "q-3", "family": "math", "ok": False, "failure": "wrong-action", "ms_done": 6.0,
         "early_conflict": False},
        {"id": "q-4", "family": "search", "ok": False, "failure": "unresolved", "ms_done": 8.0,
         "early_conflict": True},
    ]})
    _write_json(out / "cloud.json", {"tasks": [{"ok": True, "ms_done": 10.0}, {"ok": False, "ms_done": 20.0}]})
    _write_json(out / "local.json", {"tasks": [{"ok": True, "ms_done": 3.5}, {"ok": True, "ms_done": 4.5}]})
    _write_json(out / "routing_latency.json", {
        "tasks": 10,
        "repeats": 3,
        "complete": {"first_ms": 1.2, "count": 29, "p50_ms": 0.3, "p95_ms": 1.0, "p99_ms": 1.1},
        "partial": {"first_ms": 2.3, "count": 70, "p50_ms": 0.1, "p95_ms": 0.3, "p99_ms": 1.4},
    })
    _write_json(out / "long_routing.json", {
        "tasks": 814,
        "repeats": 3,
        "count": 2442,
        "p50_ms": 2.8,
        "p95_ms": 3.6,
        "p99_ms": 3.8,
        "mean_ms": 2.5,
        "digest": "a" * 64,
    })


def test_the_offline_workflow_measures_long_routing_and_simulated_local_paths() -> None:
    run = _run_scripts()["Run offline benchmarks"]

    assert "benchmark.long_routing --repeats 3 > benchmark/out/long_routing.json" in run
    assert "json.load(open(sys.argv[1]))' benchmark/out/long_routing.json" in run
    assert "run_challenge quick --quick --json" in run
    assert "run_challenge cloud --reference --engine cloud --json" in run
    assert "run_challenge local --reference --engine local --json" in run


def test_the_offline_workflow_preserves_existing_outputs_and_artifacts() -> None:
    run = _run_scripts()["Run offline benchmarks"]
    steps = _workflow()["jobs"]["performance"]["steps"]
    upload = next(step for step in steps if step.get("uses", "").startswith("actions/upload-artifact@"))

    assert "benchmark.frames" in run
    assert "benchmark.routing_latency" in run
    assert "benchmark.archive_latency" in run
    assert upload["with"]["path"].splitlines() == ["benchmark/out/*.json", "benchmark/out/*.txt"]


def test_the_workflow_always_publishes_artifacts_and_a_partial_report() -> None:
    steps = _workflow()["jobs"]["performance"]["steps"]
    summarize = next(step for step in steps if step.get("name") == "Summarize performance")
    upload = next(step for step in steps if step.get("uses", "").startswith("actions/upload-artifact@"))

    assert summarize["if"] == "always()"
    assert upload["if"] == "always()"
    assert upload["with"]["if-no-files-found"] == "warn"


def test_the_summary_reports_completed_outputs_and_lists_missing_ones(tmp_path: Path) -> None:
    out = tmp_path / "benchmark" / "out"
    out.mkdir(parents=True)
    _write_json(out / "quick.json", {"tasks": [
        {"id": "q-1", "family": "search", "ok": True, "failure": "", "ms_done": 2.0, "early_conflict": False},
    ]})

    completed = subprocess.run(
        [sys.executable, "-c", _summary_script()],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        text=True,
    )
    summary = completed.stdout

    assert "- **Quick rules (simulated):** 1/1 passed, median 2.00 ms, 0 early conflicts" in summary
    assert "### Missing or invalid outputs" in summary
    assert "- `frames.json`" in summary
    assert "- `routing_latency.json`" in summary


def test_the_summary_groups_quick_results_and_reports_routing_summaries(tmp_path: Path) -> None:
    _write_outputs(tmp_path)

    completed = subprocess.run(
        [sys.executable, "-c", _summary_script()],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        text=True,
    )
    summary = completed.stdout

    assert "| Complete | 29 | 1.2 | 0.3 | 1.0 | 1.1 |" in summary
    assert "| Partial | 70 | 2.3 | 0.1 | 0.3 | 1.4 |" in summary
    assert f"- **Digest:** `{'a' * 64}`" in summary
    assert "- **Percentiles:** P50 2.8 ms, P95 3.6 ms, P99 3.8 ms, mean 2.5 ms" in summary
    assert "- **Quick rules (simulated):** 1/4 passed, median 5.00 ms, 2 early conflicts" in summary
    assert "  - Failure reason `unresolved`: 1" in summary
    assert "  - Failure reason `wrong-action`: 2" in summary
    assert "  - Early conflicts in `math`: 1" in summary
    assert "  - Early conflicts in `search`: 1" in summary
    assert "- **Simulated scripted cloud:** 1/2 passed, median 15.00 ms" in summary
    assert "- **Simulated scripted local:** 2/2 passed, median 4.00 ms" in summary
    assert "q-1" not in summary
