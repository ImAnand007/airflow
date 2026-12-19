from collections.abc import Iterator
from pathlib import Path
import re

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
GITHUB = ROOT / ".github"
WORKFLOWS = tuple(sorted({*GITHUB.glob("workflows/*.yml"), *GITHUB.glob("workflows/*.yaml")}))
ACTIONS = tuple(sorted({*GITHUB.glob("actions/**/action.yml"), *GITHUB.glob("actions/**/action.yaml")}))
DOCUMENTS = WORKFLOWS + ACTIONS

COMMIT_SHA = re.compile(r"^[0-9a-f]{40}$")
RELEASE_COMMAND = re.compile(r"\bgh\s+release\s+(?P<verb>[a-z-]+)\b(?P<arguments>(?:[^\n]|\\\n)*)")
DRAFT_JOB = ("release.yml", "draft")
DRAFT_GATES = {"preflight", "engine", "app", "verify"}
READ_PERMISSIONS = {"contents": "read"}
WRITE_PERMISSIONS = {"contents": "write"}
ALLOWED_STATIC_MATRIX_SCRIPTS = {("python.yml", "uv sync --locked --python ${{ matrix.python-version }}")}
FULL_SUITE_SCRIPT = "uv run --no-sync python -m pytest -q"


def _path_id(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def _load_document(path: Path) -> dict[str, object]:
    document = yaml.load(path.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
    assert isinstance(document, dict)

    return document


def _as_mapping(value: object) -> dict[str, object]:
    assert isinstance(value, dict)

    return value


def _as_sequence(value: object) -> list[object]:
    assert isinstance(value, list)

    return value


def _jobs_of(document: dict[str, object]) -> dict[str, object]:
    return _as_mapping(document.get("jobs", {}))


def _named_steps(path: Path, document: dict[str, object]) -> Iterator[tuple[str, dict[str, object]]]:
    if path in ACTIONS:
        runs = _as_mapping(document["runs"])
        for step in _as_sequence(runs.get("steps", [])):
            yield "runs", _as_mapping(step)
        return

    for job_name, job in _jobs_of(document).items():
        job_configuration = _as_mapping(job)
        for step in _as_sequence(job_configuration.get("steps", [])):
            yield job_name, _as_mapping(step)


def _step_scripts(step: dict[str, object]) -> Iterator[str]:
    run_script = step.get("run")
    if isinstance(run_script, str):
        yield run_script

    with_options = step.get("with")
    if isinstance(with_options, dict) and isinstance(with_options.get("script"), str):
        yield str(with_options["script"])


def _scripts_of(path: Path, document: dict[str, object]) -> Iterator[tuple[str, str]]:
    for job_name, step in _named_steps(path, document):
        for script in _step_scripts(step):
            yield job_name, script


def _uses_references(path: Path, document: dict[str, object]) -> Iterator[str]:
    for _, step in _named_steps(path, document):
        reference = step.get("uses")
        if isinstance(reference, str):
            yield reference

    if path not in WORKFLOWS:
        return

    for job in _jobs_of(document).values():
        reference = _as_mapping(job).get("uses")
        if isinstance(reference, str):
            yield reference


def _trigger_names(document: dict[str, object]) -> set[str]:
    triggers = document.get("on")
    assert isinstance(triggers, (str, list, dict)), "workflow has no triggers"
    names = [triggers] if isinstance(triggers, str) else triggers

    return {str(name) for name in names}


def _has_write_permission(job: object) -> bool:
    permissions = _as_mapping(job).get("permissions")
    if not isinstance(permissions, dict):
        return False

    return any(str(level).lower() == "write" for level in permissions.values())


def _release_commands_in(path: Path) -> Iterator[tuple[str, str, re.Match[str]]]:
    document = _load_document(path)
    for job_name, script in _scripts_of(path, document):
        for match in RELEASE_COMMAND.finditer(script):
            yield path.name, job_name, match


def _needs_of(job: dict[str, object]) -> set[str]:
    needs = job.get("needs", [])
    if isinstance(needs, str):
        return {needs}
    if isinstance(needs, list):
        return {str(needed) for needed in needs}

    return set()


def _required_jobs(jobs: dict[str, object], name: str) -> set[str]:
    pending = list(_needs_of(_as_mapping(jobs[name])))
    required: set[str] = set()
    while pending:
        needed = pending.pop()
        if needed in required:
            continue
        required.add(needed)
        pending.extend(_needs_of(_as_mapping(jobs[needed])))

    return required


def test_the_contract_scans_workflows_and_composite_actions() -> None:
    """Discovery finds the workflow and composite action files."""

    assert WORKFLOWS and ACTIONS


@pytest.mark.parametrize("path", DOCUMENTS, ids=_path_id)
def test_actions_and_reusable_workflows_are_pinned_to_commit_shas(path: Path) -> None:
    """Every external reference is pinned to a full commit SHA."""

    document = _load_document(path)
    for reference in _uses_references(path, document):
        if reference.startswith("./"):
            continue

        name, separator, commit = reference.rpartition("@")
        assert separator and name, f"{_path_id(path)} has an invalid uses reference: {reference}"
        assert COMMIT_SHA.fullmatch(commit), f"{_path_id(path)} uses a mutable reference: {reference}"


@pytest.mark.parametrize("path", DOCUMENTS, ids=_path_id)
def test_checkout_steps_disable_persisted_credentials(path: Path) -> None:
    """Every checkout step disables persisted credentials."""

    document = _load_document(path)
    for _, step in _named_steps(path, document):
        uses = step.get("uses")
        if not isinstance(uses, str) or not uses.startswith("actions/checkout@"):
            continue

        with_options = _as_mapping(step.get("with", {}))
        persisted = str(with_options.get("persist-credentials", "")).lower()
        assert persisted == "false", f"{_path_id(path)} persists checkout credentials"


@pytest.mark.parametrize("path", WORKFLOWS, ids=_path_id)
def test_workflows_do_not_trigger_on_pull_request_target(path: Path) -> None:
    """No workflow uses the privileged pull_request_target trigger."""

    document = _load_document(path)

    assert "pull_request_target" not in _trigger_names(document)


@pytest.mark.parametrize("path", WORKFLOWS, ids=_path_id)
def test_workflows_declare_read_only_permissions(path: Path) -> None:
    """Every workflow defaults to read-only contents access."""

    document = _load_document(path)

    assert document.get("permissions") == READ_PERMISSIONS


@pytest.mark.parametrize("path", WORKFLOWS, ids=_path_id)
def test_job_permissions_only_override_read_or_the_draft_job(path: Path) -> None:
    """Job permission overrides stay minimal, with write reserved for the draft job."""

    document = _load_document(path)
    for job_name, job in _jobs_of(document).items():
        job_configuration = _as_mapping(job)
        if "permissions" not in job_configuration:
            continue

        expected = WRITE_PERMISSIONS if (path.name, job_name) == DRAFT_JOB else READ_PERMISSIONS
        assert job_configuration["permissions"] == expected


def test_only_the_release_draft_job_requests_write_permission() -> None:
    """No job other than the release draft job requests write access."""

    writers = {
        (path.name, job_name)
        for path in WORKFLOWS
        for job_name, job in _jobs_of(_load_document(path)).items()
        if _has_write_permission(job)
    }

    assert writers == {DRAFT_JOB}


def test_the_draft_job_requires_every_release_gate() -> None:
    """The writable draft job cannot run without the build and verification gates."""

    release = _load_document(GITHUB / "workflows" / "release.yml")
    required = _required_jobs(_jobs_of(release), DRAFT_JOB[1])

    assert DRAFT_GATES <= required


def test_release_commands_only_create_draft_releases() -> None:
    """Every gh release command creates a draft at an explicit target and is the draft job's."""

    release_commands = [command for path in DOCUMENTS for command in _release_commands_in(path)]

    assert release_commands
    for path_name, job_name, command in release_commands:
        arguments = command.group("arguments")
        assert (path_name, job_name) == DRAFT_JOB
        assert command.group("verb") == "create"
        assert re.search(r"(?<!\S)--draft(?!\S)", arguments)
        assert re.search(r"(?<!\S)--target(?!\S)", arguments)
        assert not re.search(r"(?<!\S)--latest(?!\S)", arguments)


@pytest.mark.parametrize("path", DOCUMENTS, ids=_path_id)
def test_shell_and_javascript_scripts_avoid_direct_interpolation(path: Path) -> None:
    """Step scripts pass expressions through environment variables instead of interpolating them."""

    document = _load_document(path)
    for _, script in _scripts_of(path, document):
        if (path.name, script) in ALLOWED_STATIC_MATRIX_SCRIPTS:
            continue

        assert "${{" not in script, f"{_path_id(path)} interpolates an expression into a script"


def _windows_logic_test_arguments() -> list[str]:
    path = GITHUB / "workflows" / "python.yml"
    document = _load_document(path)
    scripts = [script for job_name, script in _scripts_of(path, document) if job_name == "windows-logic" and "pytest" in script.split()]
    assert len(scripts) == 1

    return [word for word in scripts[0].split() if word.startswith("tests/")]


def test_windows_logic_runs_unique_existing_portable_test_files() -> None:
    """The Windows job lists each existing portable test file once."""

    arguments = _windows_logic_test_arguments()

    assert arguments
    assert len(arguments) == len(set(arguments))
    for argument in arguments:
        name = r"[a-z][a-z0-9]*(?:_[a-z0-9]+)*"
        assert re.fullmatch(rf"tests/{name}/test_{name}\.py", argument), argument
        path = ROOT / argument
        assert path.is_file(), f"windows-logic selects a missing test file: {argument}"


def test_windows_logic_keeps_the_portable_quality_summary() -> None:
    """The documented portable quality summary cases stay selected on Windows."""

    assert "tests/benchmarks/test_quality.py" in _windows_logic_test_arguments()


def test_full_suite_job_runs_every_test_without_a_file_subset() -> None:
    """The main pytest job runs the whole suite on Linux and macOS."""

    path = GITHUB / "workflows" / "python.yml"
    document = _load_document(path)
    scripts = [script for job_name, script in _scripts_of(path, document) if job_name == "pytest"]

    assert FULL_SUITE_SCRIPT in scripts
    assert all("tests/" not in script for script in scripts if "pytest" in script)
