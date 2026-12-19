import json
from pathlib import Path

import pytest

from benchmark import comparison, contenders, paired


def _sample(identifier: str, ok: bool | None, latency: float | None = None,
            cost: float | None = None, language: str = "es") -> comparison.Sample:
    outcome: dict[str, float | None] = {}
    if latency is not None:
        outcome["ms_first_action"] = latency
    if cost is not None:
        outcome["cost_usd"] = cost

    return comparison.Sample(identifier, ok, outcome, {}, language)


def _candidate(name: str, *runs: list[comparison.Sample]) -> paired.Candidate:
    return paired.Candidate(name, tuple(tuple(run) for run in runs))


def _pair_of_successes() -> tuple[paired.Candidate, paired.Candidate]:
    left = _candidate("left", [_sample("a", True), _sample("b", True)], [_sample("a", True), _sample("b", False)])
    right = _candidate("right", [_sample("a", True), _sample("b", False)], [_sample("a", True), _sample("b", False)])
    return left, right


def _write_run(path: Path, tasks: list[dict[str, object]], language: str = "es") -> str:
    path.write_text(json.dumps({"lang": language, "tasks": tasks}), encoding="utf-8")
    return str(path)


def _row(identifier: str, ok: bool | None = True, latency: float | None = None,
         cost: float | None = None) -> dict[str, object]:
    row: dict[str, object] = {"id": identifier, "ok": ok}
    if latency is not None:
        row["ms_first_action"] = latency
    if cost is not None:
        row["cost_usd"] = cost
    return row


def test_percentile_interpolates_like_the_shared_reporter() -> None:
    assert paired.percentile([10, 20, 30], 50.0) == 20.0
    assert paired.percentile([10, 20, 30, 40], 90.0) == 37.0
    assert paired.percentile([5], 90.0) == 5.0
    assert paired.percentile([], 90.0) is None


def test_stable_successes_need_every_run() -> None:
    candidate = _candidate("m", [_sample("a", True), _sample("b", True)],
                           [_sample("a", True), _sample("b", False)],
                           [_sample("a", True), _sample("b", True)])

    summary = paired.summarize_candidate(candidate, [("es", "a"), ("es", "b")])

    assert summary.stable_successes == 1
    assert summary.task_count == 2
    assert summary.successes == 5 and summary.scored_runs == 6
    assert summary.accuracy == pytest.approx(5 / 6)


def test_setup_failures_are_not_agent_failures() -> None:
    setup = comparison.Sample("a", None, {}, {"setup_failed": 1}, "es")
    candidate = _candidate("m", [setup], [_sample("a", True)], [_sample("a", True)])

    summary = paired.summarize_candidate(candidate, [("es", "a")])

    assert summary.setup_failures == 1
    assert summary.scored_runs == 2 and summary.successes == 2
    assert summary.accuracy == 1.0
    assert summary.stable_successes == 0


def test_an_unknown_cost_keeps_the_total_unknown() -> None:
    candidate = _candidate("m", [_sample("a", True, cost=0.001)], [_sample("a", True)],
                           [_sample("a", True, cost=0.003)])

    summary = paired.summarize_candidate(candidate, [("es", "a")])

    assert summary.total_cost_usd is None
    assert summary.cost_per_success is None


def test_a_complete_cost_gives_a_total_and_a_cost_per_success() -> None:
    candidate = _candidate("m", [_sample("a", True, cost=0.001), _sample("b", False, cost=0.001)],
                           [_sample("a", True, cost=0.001), _sample("b", False, cost=0.001)],
                           [_sample("a", True, cost=0.001), _sample("b", False, cost=0.001)])

    summary = paired.summarize_candidate(candidate, [("es", "a"), ("es", "b")])

    assert summary.total_cost_usd == pytest.approx(0.006)
    assert summary.successes == 3
    assert summary.cost_per_success == pytest.approx(0.002)


def test_latency_median_and_p90_pool_every_scored_run() -> None:
    candidate = _candidate("m", [_sample("a", True, latency=100), _sample("b", True, latency=130)],
                           [_sample("a", True, latency=110), _sample("b", True, latency=140)],
                           [_sample("a", True, latency=120), _sample("b", False)])

    summary = paired.summarize_candidate(candidate, [("es", "a"), ("es", "b")])

    assert summary.latency_median == 120.0
    assert summary.latency_p90 == 136.0


def test_a_paired_task_is_won_by_the_higher_success_count() -> None:
    left, right = _pair_of_successes()

    pair = paired.compare_pair(left, right, [("es", "a"), ("es", "b")])

    assert (pair.wins, pair.losses, pair.ties, pair.incomparable) == (1, 0, 1, 0)


def test_a_setup_failure_makes_a_paired_task_incomparable() -> None:
    left = _candidate("left", [_sample("a", True)], [_sample("a", True)])
    right = _candidate("right", [comparison.Sample("a", None, {}, {"setup_failed": 1}, "es")],
                       [_sample("a", True)])

    pair = paired.compare_pair(left, right, [("es", "a")])

    assert (pair.wins, pair.losses, pair.ties, pair.incomparable) == (0, 0, 0, 1)


def test_different_task_sets_are_refused() -> None:
    left = _candidate("left", [_sample("a", True)], [_sample("a", True)])
    right = _candidate("right", [_sample("b", True)], [_sample("b", True)])

    with pytest.raises(ValueError, match="same set of tasks"):
        paired.shared_task_keys([left, right])


def test_a_task_missing_from_one_run_is_refused() -> None:
    candidate = _candidate("m", [_sample("a", True), _sample("b", True)], [_sample("a", True)])

    with pytest.raises(ValueError, match="missing from one of the runs"):
        paired.samples_by_key(candidate)


def test_a_task_repeated_in_one_run_is_refused() -> None:
    candidate = _candidate("m", [_sample("a", True), _sample("a", True)])

    with pytest.raises(ValueError, match="twice"):
        paired.samples_by_key(candidate)


def _alpha_runs(tmp_path: Path) -> list[str]:
    run1 = [_row("a", True, 100, 0.25), _row("b", True, 130, 0.25), _row("c", False, cost=0.25)]
    run2 = [_row("a", True, 110, 0.25), _row("b", True, 140, 0.25), _row("c", False, cost=0.25)]
    run3 = [_row("a", True, 120, 0.25), _row("b", False, cost=0.25), _row("c", False, cost=0.25)]
    return [_write_run(tmp_path / f"alpha{index}.json", tasks)
            for index, tasks in enumerate((run1, run2, run3), start=1)]


def _beta_runs(tmp_path: Path) -> list[str]:
    run1 = [_row("a", True, 90), _row("b", True, 95), _row("c", True, 99)]
    run2 = [_row("a", True, 92), _row("b", True, 96), _row("c", False)]
    run3 = [_row("a", True, 94), _row("b", True, 97), _row("c", False)]
    return [_write_run(tmp_path / f"beta{index}.json", tasks)
            for index, tasks in enumerate((run1, run2, run3), start=1)]


def test_the_cli_reports_success_latency_and_paired_tallies(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    arguments = (["--candidate", "alpha", *_alpha_runs(tmp_path), "--candidate", "beta", *_beta_runs(tmp_path)])

    assert contenders.main(arguments) == 0
    text = capsys.readouterr().out

    assert "tasks: 3 shared by 2 candidates, 3 runs each" in text
    assert "| alpha | 1/3 | 0.556 | 120 | 136 | $2.2500 | $0.4500 | 0 |" in text
    assert "| beta | 2/3 | 0.778 | " in text
    assert "| alpha vs beta | 0 | 2 | 1 | 0 |" in text


def _secret_row(secret: str) -> dict[str, object]:
    return {"id": "a", "ok": True, "text": secret, "transcript": secret}


def test_the_cli_never_echoes_raw_task_fields(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    secret = "open the vault and type the password"
    alpha = [_write_run(tmp_path / f"alpha{index}.json", [_secret_row(secret)]) for index in range(3)]
    beta = [_write_run(tmp_path / f"beta{index}.json", [_row("a", True)]) for index in range(3)]

    contenders.main(["--candidate", "alpha", *alpha, "--candidate", "beta", *beta])
    text = capsys.readouterr().out

    assert secret not in text
    assert "vault" not in text and "password" not in text


def test_the_cli_refuses_a_repeated_run_file(tmp_path: Path) -> None:
    alpha = _alpha_runs(tmp_path)
    repeated = ["--candidate", "alpha", alpha[0], alpha[0], alpha[1]]

    with pytest.raises(SystemExit, match="different files"):
        contenders.main([*repeated, "--candidate", "beta", *_beta_runs(tmp_path)])


def test_the_cli_refuses_a_file_shared_by_two_candidates(tmp_path: Path) -> None:
    alpha = _alpha_runs(tmp_path)
    beta = _beta_runs(tmp_path)
    shared = [alpha[0], beta[1], beta[2]]

    with pytest.raises(SystemExit, match="already used"):
        contenders.main(["--candidate", "alpha", *alpha, "--candidate", "beta", *shared])


def test_the_cli_refuses_incompatible_coverage(tmp_path: Path) -> None:
    alpha = _alpha_runs(tmp_path)
    beta = [_write_run(tmp_path / f"beta{index}.json", [_row("a", True), _row("b", True), _row("d", True)])
            for index in range(3)]

    with pytest.raises(SystemExit, match="same set of tasks"):
        contenders.main(["--candidate", "alpha", *alpha, "--candidate", "beta", *beta])


def test_the_cli_refuses_a_file_that_is_not_a_result_document(tmp_path: Path) -> None:
    alpha = _alpha_runs(tmp_path)
    broken = tmp_path / "broken.json"
    broken.write_text("not json", encoding="utf-8")
    alpha[1] = str(broken)

    with pytest.raises(SystemExit, match="contenders:"):
        contenders.main(["--candidate", "alpha", *alpha, "--candidate", "beta", *_beta_runs(tmp_path)])


def test_the_cli_refuses_a_single_candidate(tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="at least two candidates"):
        contenders.main(["--candidate", "alpha", *_alpha_runs(tmp_path)])


def test_the_cli_refuses_two_files_for_a_candidate(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    alpha = _alpha_runs(tmp_path)

    with pytest.raises(SystemExit) as failure:
        contenders.main(["--candidate", "alpha", alpha[0], alpha[1]])

    error = capsys.readouterr().err
    assert failure.value.code == 2
    assert "usage:" in error and "--candidate" in error
