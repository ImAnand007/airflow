import json
from pathlib import Path

import pytest
import yaml

from tools.checks import benchmark_contract

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/performance.yml"


def _score(identifier: str, language: str, engine: str, passed: bool = True) -> dict[str, object]:
    return {
        "id": identifier,
        "lang": language,
        "family": "documents",
        "ok": passed,
        "failure": "" if passed else "turn-limit",
        "checks": {"finished": passed},
        "turns": 1,
        "steps": 1,
        "confirmations": 0,
        "extra_confirmations": 0,
        "no_effect_steps": 0,
        "ms_first_action": 1.0 if passed else None,
        "ms_done": 2.0,
        "task_route": True,
        "engine": engine,
    }


def _outputs(engine: str, passed: bool) -> dict[str, object]:
    if engine == "cloud":
        tasks = [_score("q-1", "es", engine), _score("q-2", "en", engine)]
    else:
        tasks = [_score("q-1", "es", engine), _score("q-2", "en", engine, passed)]

    return {"mode": f"scripted runtime check | simulated {engine}", "tasks": tasks}


def _quick_task(language: str, passed: bool, conflict: bool = False) -> dict[str, object]:
    return {
        "id": "q-1",
        "lang": language,
        "family": "openapp",
        "ok": passed,
        "failure": "" if passed else "wrong-action",
        "expected": 'open_app "Notes"',
        "actual": 'open_app "Notes"' if passed else "brain",
        "follow": 0,
        "expected_follow": 0,
        "early_conflict": conflict,
        "ms_done": 1.5,
    }


def _valid_documents() -> dict[str, object]:
    return {
        "frames.json": {
            "warm_up_runs": 1,
            "measured_runs": 4,
            "cases": [{
                "name": "window-1x",
                "scale": 1,
                "element_frame": [0.0, 0.0, 10.0, 10.0],
                "image_width": 10,
                "image_height": 10,
                "picture_width": 10,
                "picture_height": 10,
                "size_bytes": 123,
                "digest": "a" * 64,
                "median_ms": 2.5,
                "p95_ms": 4.0,
                "runs_ms": [1.0, 2.0, 3.0, 4.0],
            }],
        },
        "quick.json": {"mode": "quick", "tasks": [
            _quick_task("es", False), _quick_task("en", True),
        ]},
        "cloud.json": _outputs("cloud", True),
        "local.json": _outputs("local", False),
        "routing_latency.json": {
            "tasks": 2,
            "repeats": 1,
            "complete": {"first_ms": 1.0, "count": 1, "p50_ms": 2.0, "p95_ms": 2.0, "p99_ms": 2.0},
            "partial": {"first_ms": 1.5, "count": 3, "p50_ms": 0.1, "p95_ms": 0.2, "p99_ms": 0.3},
        },
        "long_routing.json": {
            "tasks": 10,
            "repeats": 3,
            "count": 30,
            "p50_ms": 1.0,
            "p95_ms": 2.0,
            "p99_ms": 3.0,
            "mean_ms": 1.5,
            "digest": "b" * 64,
        },
    }


def _write_outputs(directory: Path) -> Path:
    out = directory / "benchmark" / "out"
    out.mkdir(parents=True)
    for name, document in _valid_documents().items():
        (out / name).write_text(json.dumps(document), encoding="utf-8")
    return out


def _replace(output: Path, name: str, change: object) -> list[str]:
    path = output / name
    document = _valid_documents()[name]
    if callable(change):
        change(document)
    else:
        document = change
    path.write_text(json.dumps(document), encoding="utf-8")
    return benchmark_contract.validate_outputs(output)


def test_valid_outputs_pass_with_incomplete_local_and_quick_references(tmp_path: Path) -> None:
    output = _write_outputs(tmp_path)

    assert benchmark_contract.validate_outputs(output) == []


def test_quick_early_conflict_is_reported_as_a_regression(tmp_path: Path) -> None:
    output = _write_outputs(tmp_path)

    findings = _replace(output, "quick.json", lambda document: document["tasks"][0].update(early_conflict=True))

    assert any("quick.json" in finding and "early_conflict" in finding for finding in findings)


def test_cloud_reference_requires_every_task_to_pass(tmp_path: Path) -> None:
    output = _write_outputs(tmp_path)

    findings = _replace(output, "cloud.json", lambda document: document["tasks"][0].update(
        ok=False, failure="turn-limit",
    ))

    assert any("cloud task failed" in finding for finding in findings)


def test_cloud_and_local_must_cover_the_same_task_set(tmp_path: Path) -> None:
    output = _write_outputs(tmp_path)

    findings = _replace(output, "local.json", lambda document: document["tasks"].pop())

    assert any("scripted task sets differ" in finding for finding in findings)


def test_missing_or_malformed_json_is_reported_for_each_file(tmp_path: Path) -> None:
    output = _write_outputs(tmp_path)
    (output / "local.json").unlink()
    (output / "frames.json").write_text("{", encoding="utf-8")

    findings = benchmark_contract.validate_outputs(output)

    assert any(finding.startswith("frames.json:") for finding in findings)
    assert any(finding.startswith("local.json:") for finding in findings)


def test_frames_reject_run_count_and_statistic_mismatches(tmp_path: Path) -> None:
    output = _write_outputs(tmp_path)

    count_findings = _replace(output, "frames.json", lambda document: document["cases"][0]["runs_ms"].pop())
    median_findings = _replace(output, "frames.json", lambda document: document["cases"][0].update(median_ms=9.0))

    assert any("runs_ms must have 4 entries" in finding for finding in count_findings)
    assert any("median_ms does not match" in finding for finding in median_findings)


@pytest.mark.parametrize("timing", [float("nan"), float("inf"), -0.1])
def test_frames_reject_nonfinite_or_negative_timings(tmp_path: Path, timing: float) -> None:
    output = _write_outputs(tmp_path)

    findings = _replace(output, "frames.json", lambda document: document["cases"][0]["runs_ms"].__setitem__(0, timing))

    assert any("frames.json" in finding for finding in findings)


def test_routing_latency_rejects_partial_counts_and_incoherent_percentiles(tmp_path: Path) -> None:
    output = _write_outputs(tmp_path)

    count_findings = _replace(output, "routing_latency.json",
                              lambda document: document["complete"].update(count=2))
    percentile_findings = _replace(output, "routing_latency.json",
                                   lambda document: document["partial"].update(p50_ms=0.5))

    assert any("complete.count does not match" in finding for finding in count_findings)
    assert any("percentiles must be nondecreasing" in finding for finding in percentile_findings)


@pytest.mark.parametrize("field", ["first_ms", "p50_ms", "p95_ms", "p99_ms"])
def test_routing_latency_rejects_negative_timings(tmp_path: Path, field: str) -> None:
    output = _write_outputs(tmp_path)

    findings = _replace(output, "routing_latency.json",
                        lambda document: document["complete"].update({field: -1.0}))

    assert any("routing_latency.json" in finding for finding in findings)


def test_long_routing_rejects_wrong_counts_and_digests(tmp_path: Path) -> None:
    output = _write_outputs(tmp_path)

    count_findings = _replace(output, "long_routing.json", lambda document: document.update(count=29))
    digest_findings = _replace(output, "long_routing.json", lambda document: document.update(digest="short"))

    assert any("long_routing.count does not match" in finding for finding in count_findings)
    assert any("SHA-256" in finding for finding in digest_findings)


def test_long_routing_rejects_unordered_percentiles_and_nonfinite_mean(tmp_path: Path) -> None:
    output = _write_outputs(tmp_path)

    order_findings = _replace(output, "long_routing.json", lambda document: document.update(p95_ms=0.5))
    mean_findings = _replace(output, "long_routing.json", lambda document: document.update(mean_ms=float("nan")))

    assert any("percentiles must be nondecreasing" in finding for finding in order_findings)
    assert any("must be finite" in finding for finding in mean_findings)


def test_cli_returns_success_for_valid_outputs_and_failure_for_regressions(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    output = _write_outputs(tmp_path)

    assert benchmark_contract.main([str(output)]) == 0
    assert capsys.readouterr().err == ""

    _replace(output, "quick.json", lambda document: document["tasks"][0].update(early_conflict=True))
    status = benchmark_contract.main([str(output)])

    assert status == 1
    assert "early_conflict" in capsys.readouterr().err


def test_workflow_runs_the_verifier_after_benchmarks_without_gating_summary_or_artifacts() -> None:
    workflow = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    steps = workflow["jobs"]["performance"]["steps"]
    names = [step.get("name", "") for step in steps]
    verify = next(step for step in steps if step.get("name") == "Verify benchmark outputs")
    summarize = next(step for step in steps if step.get("name") == "Summarize performance")
    upload = next(step for step in steps if step.get("uses", "").startswith("actions/upload-artifact@"))

    assert workflow["permissions"] == {"contents": "read"}
    assert names.index("Run offline benchmarks") < names.index("Verify benchmark outputs")
    assert "tools/checks/benchmark_contract.py benchmark/out" in verify["run"]
    assert verify["if"] == "always()"
    assert summarize["if"] == "always()"
    assert upload["if"] == "always()"
