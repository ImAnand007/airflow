from __future__ import annotations

from types import SimpleNamespace

import pytest

from runtime.progress.tracker import UNVERIFIED
from runtime.session_types import Report
from runtime.taskprogress import MAXIMUM_LISTED_TYPES, prompt_line


def receipt(line: str, status: str = "done", **extra: object) -> dict[str, object]:
    return {"line": line, "status": status, **extra}


def report_with(*actions: object, **fields: object) -> Report:
    fields.setdefault("transcript", "a long task")
    return Report(lang="en", actions=list(actions), **fields)


def test_short_or_empty_progress_returns_no_prompt_line() -> None:
    empty = report_with()
    single = report_with(receipt("press #1"))
    invalid = SimpleNamespace(actions=[None, "press #1", {"line": "press #1", "status": "skipped"}])

    assert prompt_line(empty) == ""
    assert prompt_line(single) == ""
    assert prompt_line(invalid) == ""


@pytest.mark.parametrize("actions", [None, "press #1\npress #2", {"line": "press #1", "status": "done"}, 7])
def test_invalid_actions_containers_return_no_prompt_line(actions: object) -> None:
    assert prompt_line(SimpleNamespace(actions=actions)) == ""


def test_receipts_report_completed_and_blocked_operation_types_separately() -> None:
    report = report_with(
        receipt('open_app "Mail"'),
        receipt("press #12"),
        receipt("press #13"),
        receipt('type "hello"', "failed"),
        receipt("key cmd+l", "refused"),
        receipt("press #14", "stale"),
    )

    line = prompt_line(report)

    assert "completed press=2, open_app=1" in line
    assert "failed type=1" in line
    assert "refused key=1" in line
    assert "stale press=1" in line
    assert "last effective step press" in line


def test_invalid_receipt_entries_are_ignored_without_breaking_valid_ones() -> None:
    report = report_with(
        None,
        "press #1",
        7,
        {},
        {"line": 4, "status": "done"},
        {"line": "press #1", "status": 7},
        {"line": "press #1", "status": "skipped"},
        {"line": "press #1", "status": "dry_run"},
        {"line": "press #1", "status": "noop"},
        {"line": "press #1", "status": "stopped"},
        {"line": "forget #1", "status": "done"},
        {"line": "press #1 extra", "status": "done"},
        {"line": "press #1\ntype secret", "status": "done"},
        receipt("press #2"),
        receipt("press #3"),
    )

    line = prompt_line(report)

    assert "completed press=2" in line
    assert "forget" not in line and "secret" not in line


def test_non_effect_completed_steps_do_not_replace_the_last_effective_step() -> None:
    report = report_with(
        receipt("press #1"),
        receipt("draw circle #1"),
        receipt('note "remember this"'),
    )

    line = prompt_line(report)

    assert "last effective step press" in line
    assert "completed draw=1, note=1, press=1" in line


def test_remembered_steps_are_not_counted_as_the_last_effective_step() -> None:
    report = report_with(
        receipt("press #1", source="memory"),
        receipt('type "hello"'),
    )

    line = prompt_line(report)

    assert "last effective step type" in line


def test_prompt_line_contains_no_action_arguments_ids_or_paths() -> None:
    report = report_with(
        receipt('open_url "https://private.example/secret?token=abc"', detail="secret detail"),
        receipt('type "hunter2"', label="Password field", detail="typed hunter2"),
        receipt('save "~/Documents/private.txt"', "failed", detail="/Users/me/private.txt"),
        receipt("press #427", detail="pressed #427"),
        transcript="transfer hunter2 to private.example",
        answer="done private.txt",
    )

    line = prompt_line(report)

    for private in ("hunter2", "private", "secret", "427", "Documents", "Password", "token", "#", "/"):
        assert private not in line
    assert "completed open_url=1, press=1, type=1" in line
    assert "failed save=1" in line


@pytest.mark.parametrize(("no_effect_steps", "word"), [(1, "step"), (2, "steps")])
def test_pending_verification_reports_no_effect_steps_and_unverified_error(
    no_effect_steps: int, word: str
) -> None:
    report = report_with(
        receipt("press #1"),
        receipt("press #2"),
        no_effect_steps=no_effect_steps,
        error=UNVERIFIED,
    )

    line = prompt_line(report)

    assert f"pending verification: {no_effect_steps} no-effect {word}, result unverified" in line


@pytest.mark.parametrize("no_effect_steps", [True, -2, "2", 2.0, None])
def test_invalid_pending_verification_counts_are_ignored(no_effect_steps: object) -> None:
    report = report_with(
        receipt("press #1"),
        receipt("press #2"),
        no_effect_steps=no_effect_steps,
    )

    assert "pending verification" not in prompt_line(report)


def test_other_errors_do_not_claim_pending_verification() -> None:
    report = report_with(receipt("press #1"), receipt("press #2"), error="the task stopped")

    assert "pending verification" not in prompt_line(report)


def test_checklist_is_bounded_sorted_and_deterministic() -> None:
    actions = [
        receipt('open_app "Mail"'),
        receipt('open_url "https://example.com"'),
        receipt('open_path "~/Downloads"'),
        receipt('save "~/Documents/note.txt"'),
        receipt("press #1"),
        receipt('type "hello"'),
        receipt("key cmd+l"),
        receipt("scroll down"),
    ]
    report = report_with(*actions)

    first = prompt_line(report)
    second = prompt_line(report)

    assert first == second
    assert first.count("=1") == MAXIMUM_LISTED_TYPES
    assert "completed key=1, open_app=1, open_path=1, open_url=1, +4 other types" in first
    assert "last effective step scroll" in first


def test_prompt_line_never_claims_the_task_is_complete() -> None:
    report = report_with(
        receipt("press #1"),
        receipt("press #2"),
        finished=True,
    )

    line = prompt_line(report)

    assert "not proof of completion" in line
    assert "succeeded" not in line and "finished" not in line and "goal" not in line
