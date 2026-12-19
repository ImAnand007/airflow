from __future__ import annotations

import io
from pathlib import Path

import pytest

from tools.checks import commit_subjects

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
WORKFLOW_PATH = REPOSITORY_ROOT / ".github/workflows/title.yml"
TITLE_REFERENCE = "${{ github.event.pull_request.title }}"
TITLE_CONCURRENCY_GROUP = "group: title-${{ github.workflow }}-${{ github.ref }}"
TITLE_COMMAND = "printf '%s' \"$PULL_REQUEST_TITLE\" | python3 tools/checks/commit_subjects.py"
EXPENSIVE_STEP_MARKERS = ("ruff", "actionlint", "compileall", "tools/checks/links.py", "tools/checks/sizes.py")


@pytest.mark.parametrize(
    "subject",
    [
        "fix(core): guard service lifecycle",
        "feat(routes): add signed route format",
        "chore: isolate reviewed text for validation",
        "feat(api/v2)!: remove old route",
        "docs(readme): explain local setup",
    ],
)
def test_conventional_subject_passes(subject: str) -> None:
    assert commit_subjects.find_subject_problem(subject) is None


@pytest.mark.parametrize("subject_type", commit_subjects.ALLOWED_TYPES)
def test_each_allowed_type_is_accepted(subject_type: str) -> None:
    assert commit_subjects.find_subject_problem(f"{subject_type}(scope): describe the change") is None


@pytest.mark.parametrize(
    ("subject", "expected_reason"),
    [
        ("", "subject is empty"),
        ("   ", "subject is empty"),
        ("feature(core): unsupported type", "type must be one of"),
        ("Fix(core): uppercase type", "subject must match"),
        ("fix(Core): uppercase scope", "subject must match"),
        ("fix(): empty scope", "subject must match"),
        ("fix(core) missing colon", "subject must match"),
        ("fix(core): ", "subject must match"),
        ("fix(core):  extra space", "subject must match"),
        (" fix(core): leading space", "subject must match"),
        ("fix(core): trailing space ", "subject must match"),
        ("fix(core): first line\nsecond line", "subject must be one printable line"),
        ("fix(core): tab\there", "subject must be one printable line"),
        ("fix(core): control \x1b character", "subject must be one printable line"),
        ("fix(core): em \u2014 dash", "subject must not contain an em dash"),
    ],
)
def test_nonconventional_subject_is_rejected_with_reason(subject: str, expected_reason: str) -> None:
    problem = commit_subjects.find_subject_problem(subject)

    assert problem is not None
    assert expected_reason in problem


def test_subject_at_length_limit_passes() -> None:
    prefix = "fix(core): "
    subject = prefix + "a" * (commit_subjects.MAXIMUM_SUBJECT_CHARACTERS - len(prefix))

    assert len(subject) == commit_subjects.MAXIMUM_SUBJECT_CHARACTERS
    assert commit_subjects.find_subject_problem(subject) is None


def test_subject_above_length_limit_is_rejected() -> None:
    prefix = "fix(core): "
    subject = prefix + "a" * (commit_subjects.MAXIMUM_SUBJECT_CHARACTERS - len(prefix) + 1)

    problem = commit_subjects.find_subject_problem(subject)

    assert problem == (
        f"subject exceeds {commit_subjects.MAXIMUM_SUBJECT_CHARACTERS} characters"
    )


@pytest.mark.parametrize(
    ("raw_subject", "expected_subject"),
    [
        ("fix(core): guard service lifecycle\n", "fix(core): guard service lifecycle"),
        ("fix(core): guard service lifecycle\r\n", "fix(core): guard service lifecycle"),
        ("fix(core): guard service lifecycle", "fix(core): guard service lifecycle"),
    ],
)
def test_read_subject_strips_one_trailing_line_ending(raw_subject: str, expected_subject: str) -> None:
    assert commit_subjects.read_subject(io.StringIO(raw_subject)) == expected_subject


def test_read_subject_keeps_extra_lines_for_validation() -> None:
    subject = commit_subjects.read_subject(io.StringIO("fix(core): first line\nsecond line\n"))

    assert subject == "fix(core): first line\nsecond line"
    assert commit_subjects.find_subject_problem(subject) == "subject must be one printable line"


def test_run_accepts_valid_subject_without_output() -> None:
    errors = io.StringIO()

    exit_code = commit_subjects.run(io.StringIO("fix(core): guard service lifecycle\n"), errors)

    assert exit_code == 0
    assert errors.getvalue() == ""


def test_run_rejects_invalid_subject_without_echoing_title() -> None:
    errors = io.StringIO()

    exit_code = commit_subjects.run(io.StringIO("feature(core): private title\n"), errors)

    assert exit_code == 1
    assert "type must be one of" in errors.getvalue()
    assert "private title" not in errors.getvalue()


def test_title_workflow_checks_only_pull_request_title_events() -> None:
    workflow = WORKFLOW_PATH.read_text(encoding="utf-8")

    assert "name: title" in workflow
    assert "on:\n  pull_request:\n    types: [opened, edited, synchronize, reopened]" in workflow


def test_title_workflow_owns_its_concurrency_group() -> None:
    workflow = WORKFLOW_PATH.read_text(encoding="utf-8")

    assert workflow.count("group:") == 1
    assert TITLE_CONCURRENCY_GROUP in workflow
    assert "cancel-in-progress: true" in workflow


def test_title_workflow_is_read_only_and_runs_no_expensive_steps() -> None:
    workflow = WORKFLOW_PATH.read_text(encoding="utf-8")

    assert "permissions:\n  contents: read" in workflow
    assert "write" not in workflow
    assert workflow.count("run:") == 1
    assert all(marker not in workflow for marker in EXPENSIVE_STEP_MARKERS)


def test_title_workflow_passes_title_through_environment_only() -> None:
    workflow = WORKFLOW_PATH.read_text(encoding="utf-8")

    assert f"PULL_REQUEST_TITLE: {TITLE_REFERENCE}" in workflow
    assert workflow.count(TITLE_REFERENCE) == 1
    assert TITLE_COMMAND in workflow
