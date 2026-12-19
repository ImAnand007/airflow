import json
from pathlib import Path

import pytest

from benchmark import comparison, comparison_report


def _run(*rows: dict[str, object]) -> list[comparison.Sample]:
    return [comparison.sample_from_mapping(row) for row in rows]


@pytest.mark.parametrize("row", [{"ok": True}, [], {"id": []}])
def test_invalid_rows_are_refused(row: object) -> None:
    with pytest.raises(ValueError):
        comparison.sample_from_mapping(row)


@pytest.mark.parametrize("entry", [None, 1, {}, {"rows": None}, {"rows": {}}, {"rows": ""}])
def test_a_bad_group_invalidates_the_whole_run(entry: object) -> None:
    with pytest.raises(ValueError, match="fixture"):
        comparison.samples_of({"results": [{"rows": [{"id": "a"}]}, entry]}, "fixture")


def test_unknown_documents_are_refused() -> None:
    with pytest.raises(ValueError, match="no tasks and no results"):
        comparison.samples_of({"something": "else"})


def test_boolean_counts_are_missing() -> None:
    sample = comparison.sample_from_mapping({"id": "a", "confirmations": True})

    assert sample.outcome == {"confirmations": None}


def test_commands_match_by_language_and_id_even_when_groups_move() -> None:
    spanish = {"lang": "es", "rows": [{"id": "shared", "ms_first_action": 190, "ok": True}]}
    english = {"lang": "en", "rows": [{"id": "shared", "ms_first_action": 25, "ok": False}]}
    runs = [comparison.samples_of({"results": groups}) for groups in
            ([spanish, english], [english, spanish], [spanish, english])]

    summaries = comparison.summarize_runs(runs)
    text = comparison_report.render(summaries, ["one", "two", "three"])

    assert [summary.outcome["ms_first_action"].median for summary in summaries] == [190, 25]
    assert "es:shared | ok | ok | ok" in text
    assert "en:shared | BAD | BAD | BAD" in text


def test_duplicate_ids_within_a_language_are_refused() -> None:
    run = comparison.samples_of({"results": [{"lang": "es", "rows": [{"id": "a"}, {"id": "a"}]}]})

    with pytest.raises(ValueError, match="twice"):
        comparison.summarize_runs([run])


def test_task_files_keep_outcome_and_stage_separate(tmp_path: Path) -> None:
    path = tmp_path / "tasks.es.json"
    tasks = [{"id": "one", "ok": True, "seconds": 2, "setup_seconds": 12, "redirect_count": 1},
             {"id": "two", "ok": False}]
    path.write_text(json.dumps({"lang": "es", "tasks": tasks}), encoding="utf-8")

    samples = comparison_report.read_samples(str(path))

    assert [sample.id for sample in samples] == ["one", "two"]
    assert samples[0].outcome == {"seconds": 2}
    assert samples[0].stage == {"setup_seconds": 12, "redirect_count": 1}


def test_three_matched_runs_summarize_each_measurement_separately() -> None:
    runs = [_run({"id": "a", "ok": count != 1, "ms_done": 100 + count * 20, "setup_seconds": 8 + count,
                  "confirmations": count, "false_activations": count % 2, "no_effect_steps": count * 2})
            for count in (0, 1, 2)]

    summary, = comparison.summarize_runs(runs)
    metric = summary.outcome["ms_done"]

    assert (metric.minimum, metric.median, metric.maximum) == (100, 120, 140)
    assert metric.present == 3 and metric.missing_runs() == ()
    assert summary.matched and summary.ok_runs == (True, False, True)
    assert summary.outcome["confirmations"].median == 1
    assert summary.outcome["false_activations"].median == 0
    assert summary.outcome["no_effect_steps"].maximum == 4
    assert "setup_seconds" not in summary.outcome
    assert summary.stage["setup_seconds"].median == 9


def test_missing_measurements_are_named_and_excluded_from_the_median() -> None:
    runs = [_run({"id": "a", "cost_usd": 0.001}), _run({"id": "a"}), _run({"id": "a", "cost_usd": 0.003})]

    summaries = comparison.summarize_runs(runs)
    text = comparison_report.render(summaries, ["one", "two", "three"])

    assert summaries[0].outcome["cost_usd"].present == 2
    assert "| a | cost_usd | 0.001 | - | 0.003 | 0.001 | 0.002 | 0.003 | run 2 |" in text
    assert "## outcome" in text and "## stage" in text
    assert "not captured in any run:" in text and "no_effect_steps" in text
    assert "no_effect_steps" not in summaries[0].outcome
    assert "cost_usd" not in comparison.uncaptured_metrics(summaries)


def test_missing_ids_and_short_runs_are_flagged() -> None:
    runs = [_run({"id": "a"}, {"id": "b", "ms_done": 2}), _run({"id": "a"})]

    summaries = comparison.summarize_runs(runs)
    text = comparison_report.render(summaries, ["one", "two"])

    assert summaries[0].matched and summaries[1].runs_missing == (1,)
    assert summaries[1].ok_runs == (None, None)
    assert "b: no sample in run 2" in text and "| b (unmatched) |" in text
    assert "fewer than 3 runs" in text


def test_small_costs_round_trip_without_becoming_zero() -> None:
    for cost in (0.000001, 0.000002, 0.000049):
        assert float(comparison_report.fmt_number(cost)) == cost


def test_a_metric_captured_only_for_other_ids_is_explicitly_missing() -> None:
    run = _run({"id": "a", "confirmations": 1}, {"id": "b"})

    text = comparison_report.render(comparison.summarize_runs([run]), ["one"])

    assert "| b | confirmations | - | - | - | - | run 1 |" in text
