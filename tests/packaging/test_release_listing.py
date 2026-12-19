import json
import subprocess
from pathlib import Path

import pytest

from tests.support.release_fakes import (
    RELEASE_ENDPOINT,
    RELEASES_ENDPOINT,
    SHA,
    TAG,
    TAG_ENDPOINT,
    FakeGitHub,
    build_completed_process,
    build_environment,
    build_project_file,
    build_tag_response,
)
from tools.packaging import version


@pytest.fixture
def project_file(tmp_path: Path) -> Path:
    """Write a pyproject.toml with the release's project version."""
    return build_project_file(tmp_path)


def test_the_guard_main_refuses_an_existing_draft_release(
    project_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    github = FakeGitHub()
    github.responses[TAG_ENDPOINT] = build_tag_response(SHA)
    github.responses[RELEASES_ENDPOINT] = [{"tag_name": TAG, "draft": True}]

    status = version.guard_main(build_environment(), project_file, github)

    assert status == 1
    assert "already exists" in capsys.readouterr().err


def test_the_guard_main_allows_other_tags_in_the_release_listing(project_file: Path) -> None:
    github = FakeGitHub()
    github.responses[TAG_ENDPOINT] = build_tag_response(SHA)
    github.responses[RELEASES_ENDPOINT] = [{"tag_name": "v1.0.0", "draft": True}]

    status = version.guard_main(build_environment(), project_file, github)

    assert status == 0


@pytest.mark.parametrize(
    "releases",
    [
        [{"draft": True}],
        ["v1.4.2"],
        [{"tag_name": 7}],
        {"tag_name": TAG},
    ],
)
def test_the_guard_main_fails_closed_on_a_malformed_release_listing(
    project_file: Path, capsys: pytest.CaptureFixture[str], releases: object
) -> None:
    github = FakeGitHub()
    github.responses[TAG_ENDPOINT] = build_tag_response(SHA)
    github.responses[RELEASES_ENDPOINT] = releases

    status = version.guard_main(build_environment(), project_file, github)

    assert status == 1
    assert capsys.readouterr().err.startswith("::error::")


def test_the_guard_main_refuses_a_draft_release_on_a_later_page(
    project_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    commands: list[list[str]] = []
    pages = '[{"tag_name": "v1.0.0", "draft": true}][{"tag_name": "v1.4.2", "draft": true}]'

    def runner(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        commands.append(command)
        if command[-1] == TAG_ENDPOINT:
            return build_completed_process(0, stdout=json.dumps(build_tag_response(SHA)))
        if command[-1] == RELEASE_ENDPOINT:
            return build_completed_process(1, stderr="gh: Not Found (HTTP 404)")
        return build_completed_process(0, stdout=pages)

    status = version.guard_main(
        build_environment(), project_file, lambda endpoint: version.github_metadata(endpoint, runner)
    )

    assert status == 1
    assert "already exists" in capsys.readouterr().err
    assert "--paginate" in commands[-1]


def test_github_metadata_treats_only_a_missing_object_as_absent() -> None:
    missing = build_completed_process(1, stderr="gh: Not Found (HTTP 404)")

    result = version.github_metadata("repos/x/y/releases/tags/v1", lambda *args, **kwargs: missing)

    assert result is None


def test_github_metadata_fails_closed_on_an_api_error() -> None:
    failed = build_completed_process(1, stderr="gh: Bad credentials (HTTP 401)")

    with pytest.raises(version.ReleaseValidationError):
        version.github_metadata("repos/x/y/releases/tags/v1", lambda *args, **kwargs: failed)


def test_github_metadata_fails_closed_when_the_cli_cannot_run() -> None:
    def unavailable(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
        raise OSError("gh is missing")

    with pytest.raises(version.ReleaseValidationError):
        version.github_metadata("repos/x/y/releases/tags/v1", unavailable)


def test_github_metadata_fails_closed_on_a_timeout() -> None:
    def timed_out(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
        raise subprocess.TimeoutExpired(["gh", "api"], 30)

    with pytest.raises(version.ReleaseValidationError):
        version.github_metadata("repos/x/y/releases/tags/v1", timed_out)


def test_github_metadata_paginates_the_release_listing() -> None:
    commands: list[list[str]] = []
    pages = '[{"tag_name": "v1.0.0", "draft": true}][{"tag_name": "v1.4.2", "draft": true}]'

    def runner(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        commands.append(command)
        return build_completed_process(0, stdout=pages)

    result = version.github_metadata(RELEASES_ENDPOINT, runner)

    assert result == [
        {"tag_name": "v1.0.0", "draft": True},
        {"tag_name": "v1.4.2", "draft": True},
    ]
    assert "--paginate" in commands[0]
    assert commands[0][-1] == RELEASES_ENDPOINT


def test_github_metadata_fails_closed_on_a_missing_release_listing() -> None:
    missing = build_completed_process(1, stderr="gh: Not Found (HTTP 404)")

    with pytest.raises(version.ReleaseValidationError):
        version.github_metadata(RELEASES_ENDPOINT, lambda *args, **kwargs: missing)


@pytest.mark.parametrize(
    "stdout",
    ["", "   ", "{}", "[]{}", "[[]]", '[]{"message": "oops"}', '[{"tag_name": "v1.0.0"}]tru'],
)
def test_github_metadata_fails_closed_on_a_malformed_release_page(stdout: str) -> None:
    malformed = build_completed_process(0, stdout=stdout)

    with pytest.raises(version.ReleaseValidationError):
        version.github_metadata(RELEASES_ENDPOINT, lambda *args, **kwargs: malformed)
