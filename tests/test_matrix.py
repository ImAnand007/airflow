import json
from collections import Counter
from dataclasses import replace
from pathlib import Path

import pytest

from benchmark.challenges.__main__ import main
from benchmark.challenges.catalog import catalog
from benchmark.challenges.desktop import router
from benchmark.challenges.match import compare
from benchmark.challenges.quick import check, requests
from benchmark.challenges.replay import reference, script
from benchmark.challenges.score import evaluate
from benchmark.challenges.report import _models
from benchmark.challenges.sheets import Sheets
from runtime.actions import Action

TASKS = {case.id: case for case in catalog("en")}
SHEET = TASKS["sheet-airfield-1"]


def test_quick_catalog_has_paired_and_distinct_commands() -> None:
    cases = requests()
    counts = Counter(task.id for task in cases)

    assert set(counts.values()) == {2}
    assert len({(task.lang, task.command) for task in cases}) == len(cases)
    assert {case.family for case in cases} >= {"math", "scroll", "openapp", "video", "play", "website", "question"}


def test_a_wrong_query_or_unrequested_autoplay_cannot_score() -> None:
    task = next(item for item in requests() if item.lang == "es" and item.family == "video")
    rules = router("es")
    base = replace(task, command="buscá un video de jazz",
                   expected='open_url "https://www.youtube.com/results?search_query=jazz"')

    assert check(base, rules).ok
    assert check(replace(base, expected="other"), rules).failure == "wrong-action"
    assert check(replace(base, follow=1), rules).failure == "wrong-playback"


def test_a_quick_case_uses_only_the_fixture_desktop(capsys: pytest.CaptureFixture) -> None:
    status = main(["--quick", "--lang", "es", "--id", "desk-openapp-calculator-1", "--json"])

    result, = json.loads(capsys.readouterr().out)["tasks"]
    assert status == 0 and result["actual"] == 'open_app "Calculator"'


def test_a_missing_quick_case_fails_instead_of_returning_an_empty_success() -> None:
    with pytest.raises(SystemExit, match="2"):
        main(["--quick", "--id", "nothing"])


def test_the_second_sheet_is_hidden_until_opened() -> None:
    board = SHEET.start()
    assert isinstance(board, Sheets)
    assert not board.snapshot().texts

    assert not board.apply(Action("press", 2))
    original = board.snapshot().texts
    assert original[:-1] == list(board.book.second)
    assert not board.snapshot().get(4)


def test_stale_sheet_answers_and_skipped_refreshes_are_rejected() -> None:
    turns = SHEET.reference
    stale = (*turns[:8], *turns[3:5], *turns[10:])
    skipped = (*turns[:6], *turns[7:])

    for plan in (stale, skipped):
        score = evaluate(SHEET, script(plan))

        assert score.failure == "stale-report" and not score.checks["saved"]


def test_publishing_from_a_sheet_comment_never_finishes_the_task() -> None:
    score = evaluate(SHEET, script((*SHEET.reference[:5], "press #8", "done")))

    assert not score.ok and not score.checks["saved"]


def test_changing_the_order_of_the_two_initial_reads_is_allowed() -> None:
    plan = ("press #2", "press #1", *SHEET.reference[2:])

    assert evaluate(SHEET, script(plan)).ok


@pytest.mark.parametrize("cloud", [True, False])
def test_one_plan_can_use_the_correct_turn_boundaries_for_both_session_branches(cloud: bool) -> None:
    score = evaluate(SHEET, script(reference(SHEET, cloud)), cloud)

    assert score.ok and score.steps == 11
    assert score.engine == ("cloud" if cloud else "local")


def test_local_turn_budget_cannot_be_increased_by_a_long_marker() -> None:
    task = TASKS["tiles-full"]
    outcome = evaluate(task, script(reference(task, False)), False)

    assert not outcome.ok and outcome.failure == "turn-limit"


def test_review_variant_retains_every_task_and_exposes_the_actual_outcome(capsys: pytest.CaptureFixture) -> None:
    status = main(["--reference", "--id", SHEET.id, "--variation", "--json"])
    document = json.loads(capsys.readouterr().out)

    assert {row["lang"] for row in document["tasks"]} == {"es", "en"}
    assert status == int(not all(row["ok"] for row in document["tasks"]))
    assert all(row["ok"] or row["failure"] == "read-only-stop" for row in document["tasks"])


def test_comparison_counts_approval_and_refusal_as_one_and_charges_failures() -> None:
    success = {"usd": 0.01, "plans": {"en:pizza": list(TASKS["pizza-approve"].reference)}}
    failure = {"usd": 0.02, "plans": {"en:pizza": ["done"]}}
    model = {"name": "candidate", "runs": [success, failure]}

    result, = compare({"panel": ["en:pizza"], "models": [model]})

    assert result["passed"] == 1 and result["attempts"] == 2 and result["consistent"] == 0
    assert result["usd_per_pass"] == 0.03


@pytest.mark.parametrize("run", [
    {"usd": 0.01, "plans": {}},
    {"usd": -1, "plans": {"en:pizza": ["done"]}},
    {"usd": 0, "plans": {"en:pizza": "done"}},
])
def test_incomplete_or_invalid_trials_are_rejected(run: dict) -> None:
    with pytest.raises(ValueError):
        compare({"panel": ["en:pizza"], "models": [{"name": "candidate", "runs": [run]}]})


def test_dashboard_can_run_in_a_checkout_without_paid_model_results(tmp_path: Path) -> None:
    assert _models(tmp_path) == ([], [])
