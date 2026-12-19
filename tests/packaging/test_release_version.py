from pathlib import Path

import pytest
import yaml

from tests.support.release_fakes import (
    ANNOTATED_ENDPOINT, OLD_SHA, RELEASE_ENDPOINT, RELEASES_ENDPOINT, SHA, TAG, TAG_ENDPOINT,
    FakeGitHub, build_annotated_response, build_environment, build_project_file,
    build_push_request, build_release_request, build_release_response, build_tag_response,
)
from tools.packaging import version

WORKFLOW = Path(__file__).resolve().parents[2] / ".github/workflows/release.yml"


@pytest.fixture
def project_file(tmp_path: Path) -> Path:
    """Write a pyproject.toml with the release's project version."""
    return build_project_file(tmp_path)


def test_a_manual_release_on_main_without_a_tag_is_refused() -> None:
    problems = version.release_guard_problems(build_release_request(), None, False)

    assert any("does not exist" in problem for problem in problems)


def test_a_manual_release_on_main_refuses_a_tag_for_another_commit() -> None:
    problems = version.release_guard_problems(build_release_request(), OLD_SHA, False)

    assert any("points to another commit" in problem for problem in problems)


def test_a_manual_release_on_main_allows_a_tag_at_the_exact_commit() -> None:
    assert version.release_guard_problems(build_release_request(), SHA, False) == []


def test_a_manual_release_refuses_an_existing_release() -> None:
    problems = version.release_guard_problems(build_release_request(), SHA, True)

    assert any("already exists" in problem for problem in problems)


def test_a_push_tag_at_the_exact_commit_passes() -> None:
    assert version.release_guard_problems(build_push_request(), SHA, False) == []


def test_a_push_tag_must_point_to_the_exact_push_commit() -> None:
    problems = version.release_guard_problems(build_push_request(), OLD_SHA, False)

    assert any("points to another commit" in problem for problem in problems)


def test_a_push_tag_must_exist_remotely() -> None:
    problems = version.release_guard_problems(build_push_request(), None, False)

    assert any("does not exist" in problem for problem in problems)


def test_a_manual_release_on_the_matching_tag_requires_that_tag() -> None:
    request = build_release_request(ref=f"refs/tags/{TAG}", ref_name=TAG, ref_type="tag")

    problems = version.release_guard_problems(request, None, False)

    assert any("does not exist" in problem for problem in problems)


def test_a_manual_release_on_the_matching_tag_accepts_the_exact_tag() -> None:
    request = build_release_request(ref=f"refs/tags/{TAG}", ref_name=TAG, ref_type="tag")

    assert version.release_guard_problems(request, SHA, False) == []


@pytest.mark.parametrize("commit_sha", ["", "abc", SHA.upper(), f"{SHA}\n", "g" * 40])
def test_the_guard_requires_a_full_commit_sha(commit_sha: str) -> None:
    problems = version.release_guard_problems(build_release_request(commit_sha=commit_sha), SHA, False)

    assert problems == ["The release guard needs the exact 40-character commit sha"]


def test_the_guard_main_accepts_a_new_release_for_an_existing_tag(project_file: Path) -> None:
    github = FakeGitHub()
    github.responses[TAG_ENDPOINT] = build_tag_response(SHA)
    github.responses[RELEASES_ENDPOINT] = []

    status = version.guard_main(build_environment(), project_file, github)

    assert status == 0
    assert github.requested == [TAG_ENDPOINT, RELEASE_ENDPOINT, RELEASES_ENDPOINT]


def test_the_guard_main_refuses_a_manual_release_without_a_tag(
    project_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    github = FakeGitHub()

    status = version.guard_main(build_environment(), project_file, github)

    assert status == 1
    assert "does not exist" in capsys.readouterr().err


def test_the_guard_main_accepts_a_push_tag_at_the_exact_commit(project_file: Path) -> None:
    github = FakeGitHub()
    github.responses[TAG_ENDPOINT] = build_tag_response(SHA)
    github.responses[RELEASES_ENDPOINT] = []
    environment = build_environment(
        **{
            version.EVENT_NAME: "push",
            version.EVENT_REF: f"refs/tags/{TAG}",
            version.EVENT_REF_NAME: TAG,
            version.EVENT_REF_TYPE: "tag",
            version.ASKED_VERSION: "",
        }
    )

    status = version.guard_main(environment, project_file, github)

    assert status == 0
    assert github.requested == [TAG_ENDPOINT, RELEASE_ENDPOINT, RELEASES_ENDPOINT]


def test_the_guard_main_refuses_a_tag_pointing_to_an_old_commit(
    project_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    github = FakeGitHub()
    github.responses[TAG_ENDPOINT] = build_tag_response(OLD_SHA)

    status = version.guard_main(build_environment(), project_file, github)

    assert status == 1
    error = capsys.readouterr().err
    assert error.startswith("::error::")
    assert "points to another commit" in error


def test_the_guard_main_refuses_an_existing_release(
    project_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    github = FakeGitHub()
    github.responses[TAG_ENDPOINT] = build_tag_response(SHA)
    github.responses[RELEASE_ENDPOINT] = build_release_response()

    status = version.guard_main(build_environment(), project_file, github)

    assert status == 1
    assert "already exists" in capsys.readouterr().err


def test_the_guard_main_resolves_an_annotated_tag_to_its_commit(project_file: Path) -> None:
    github = FakeGitHub()
    github.responses[TAG_ENDPOINT] = build_annotated_response(OLD_SHA)
    github.responses[ANNOTATED_ENDPOINT] = build_tag_response(SHA)
    github.responses[RELEASES_ENDPOINT] = []

    status = version.guard_main(build_environment(), project_file, github)

    assert status == 0
    assert github.requested == [TAG_ENDPOINT, ANNOTATED_ENDPOINT, RELEASE_ENDPOINT, RELEASES_ENDPOINT]


def test_the_guard_main_refuses_a_push_tag_that_points_to_an_old_commit(
    project_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    github = FakeGitHub()
    github.responses[TAG_ENDPOINT] = build_tag_response(OLD_SHA)
    environment = build_environment(
        **{
            version.EVENT_NAME: "push",
            version.EVENT_REF: f"refs/tags/{TAG}",
            version.EVENT_REF_NAME: TAG,
            version.EVENT_REF_TYPE: "tag",
            version.ASKED_VERSION: "",
        }
    )

    status = version.guard_main(environment, project_file, github)

    assert status == 1
    assert "points to another commit" in capsys.readouterr().err


@pytest.mark.parametrize(
    "response",
    [
        {"object": {"type": "commit", "sha": "not-a-sha"}},
        {"object": {"type": "tag", "sha": OLD_SHA}},
        {"object": {"type": "blob", "sha": OLD_SHA}},
        {},
    ],
)
def test_the_guard_main_fails_closed_on_malformed_tag_metadata(
    project_file: Path, capsys: pytest.CaptureFixture[str], response: object
) -> None:
    github = FakeGitHub()
    github.responses[TAG_ENDPOINT] = response

    status = version.guard_main(build_environment(), project_file, github)

    assert status == 1
    assert capsys.readouterr().err.startswith("::error::")


def test_the_guard_main_fails_closed_without_a_repository(
    project_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    environment = build_environment()
    del environment[version.REPOSITORY]
    github = FakeGitHub()

    status = version.guard_main(environment, project_file, github)

    assert status == 1
    assert "GITHUB_REPOSITORY" in capsys.readouterr().err
    assert github.requested == []


def test_the_guard_main_fails_closed_without_a_commit_sha(
    project_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    environment = build_environment()
    del environment[version.COMMIT_SHA]
    github = FakeGitHub()

    status = version.guard_main(environment, project_file, github)

    assert status == 1
    assert "commit sha" in capsys.readouterr().err
    assert github.requested == []


def test_the_guard_main_fails_closed_when_the_api_is_unavailable(
    project_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def unavailable(endpoint: str) -> object | None:
        raise version.ReleaseValidationError(f"Could not read GitHub metadata for {endpoint}")

    status = version.guard_main(build_environment(), project_file, unavailable)

    assert status == 1
    assert capsys.readouterr().err.startswith("::error::")


def test_the_workflow_runs_the_guard_with_exact_event_identity() -> None:
    workflow = yaml.safe_load(WORKFLOW.read_text())
    steps = workflow["jobs"]["version"]["steps"]
    guard = next(step for step in steps if step.get("run") == "python3 tools/packaging/version.py --guard")

    assert guard["env"]["GH_TOKEN"] == "${{ github.token }}"
    assert guard["env"]["GITHUB_SHA"] == "${{ github.sha }}"
    assert guard["env"]["GITHUB_REF"] == "${{ github.ref }}"
    assert guard["env"]["GITHUB_REF_NAME"] == "${{ github.ref_name }}"
    assert guard["env"]["GITHUB_REF_TYPE"] == "${{ github.ref_type }}"
    assert guard["env"]["GITHUB_REPOSITORY"] == "${{ github.repository }}"
    triggers = workflow["on"] if "on" in workflow else workflow[True]
    assert "workflow_dispatch" in triggers
    assert triggers["push"]["tags"] == ["v[0-9]+.[0-9]+.[0-9]+*"]


def test_the_workflow_runs_the_guard_immediately_before_the_draft() -> None:
    workflow = yaml.safe_load(WORKFLOW.read_text())
    steps = workflow["jobs"]["draft"]["steps"]
    guard_index = next(
        index
        for index, step in enumerate(steps)
        if step.get("run") == "python3 tools/packaging/version.py --guard"
    )
    guard = steps[guard_index]

    assert steps[guard_index + 1]["name"] == "Make the draft"
    assert guard["env"]["GH_TOKEN"] == "${{ github.token }}"
    assert guard["env"]["ASKED"] == "${{ inputs.version }}"
    assert guard["env"]["GITHUB_SHA"] == "${{ github.sha }}"
    assert guard["env"]["GITHUB_REF"] == "${{ github.ref }}"
    assert guard["env"]["GITHUB_REF_NAME"] == "${{ github.ref_name }}"
    assert guard["env"]["GITHUB_REF_TYPE"] == "${{ github.ref_type }}"
    assert guard["env"]["GITHUB_REPOSITORY"] == "${{ github.repository }}"


def test_the_draft_never_creates_a_tag_implicitly_or_overwrites_a_release() -> None:
    workflow = yaml.safe_load(WORKFLOW.read_text())
    step = workflow["jobs"]["draft"]["steps"][-1]
    script = step["run"]

    assert "--verify-tag" in script
    assert "--draft" in script
    assert '--target "$GITHUB_SHA"' in script
    assert "--clobber" not in script
    assert "--latest" not in script


def test_the_workflow_keeps_the_manual_version_input_and_read_only_guards() -> None:
    workflow = yaml.safe_load(WORKFLOW.read_text())
    triggers = workflow["on"] if "on" in workflow else workflow[True]
    version_input = triggers["workflow_dispatch"]["inputs"]["version"]

    assert version_input["required"] is True
    assert workflow["jobs"]["version"]["permissions"] == {"contents": "read"}
    assert workflow["jobs"]["preflight"]["permissions"] == {"contents": "read"}
    assert workflow["jobs"]["draft"]["permissions"] == {"contents": "write"}
