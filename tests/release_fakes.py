import subprocess
from pathlib import Path

import pytest

from tools.packaging import version

REPOSITORY = "galfrevn/frx"
SHA = "a" * 40
OLD_SHA = "b" * 40
RELEASE = "1.4.2"
TAG = f"v{RELEASE}"
TAG_ENDPOINT = f"repos/{REPOSITORY}/git/ref/tags/{TAG}"
ANNOTATED_ENDPOINT = f"repos/{REPOSITORY}/git/tags/{OLD_SHA}"
RELEASE_ENDPOINT = f"repos/{REPOSITORY}/releases/tags/{TAG}"
RELEASES_ENDPOINT = f"repos/{REPOSITORY}/releases?per_page=100"


class FakeGitHub:
    def __init__(self) -> None:
        self.responses: dict[str, object | None] = {}
        self.requested: list[str] = []

    def __call__(self, endpoint: str) -> object | None:
        """Record the endpoint and return the configured response."""
        self.requested.append(endpoint)
        return self.responses.get(endpoint)


def build_release_request(**changes: str) -> version.ReleaseRequest:
    """Build a manual release request with optional field overrides."""
    fields = {
        "event_name": "workflow_dispatch",
        "ref": "refs/heads/main",
        "ref_name": "main",
        "ref_type": "branch",
        "asked_version": RELEASE,
        "project_version": RELEASE,
        "commit_sha": SHA,
    }
    fields.update(changes)

    return version.ReleaseRequest(**fields)


def build_push_request(**changes: str) -> version.ReleaseRequest:
    """Build a tag push release request with optional field overrides."""
    fields = {
        "event_name": "push",
        "ref": f"refs/tags/{TAG}",
        "ref_name": TAG,
        "ref_type": "tag",
        "asked_version": "",
        "project_version": RELEASE,
        "commit_sha": SHA,
    }
    fields.update(changes)

    return version.ReleaseRequest(**fields)


def build_environment(**changes: str) -> dict[str, str]:
    """Build a workflow environment with optional field overrides."""
    environment = {
        version.EVENT_NAME: "workflow_dispatch",
        version.EVENT_REF: "refs/heads/main",
        version.EVENT_REF_NAME: "main",
        version.EVENT_REF_TYPE: "branch",
        version.ASKED_VERSION: RELEASE,
        version.COMMIT_SHA: SHA,
        version.REPOSITORY: REPOSITORY,
    }
    environment.update(changes)

    return environment


def build_tag_response(sha: str) -> dict[str, object]:
    """Build a lightweight tag reference response pointing at a commit."""
    return {"object": {"type": "commit", "sha": sha}}


def build_annotated_response(sha: str) -> dict[str, object]:
    """Build an annotated tag response pointing at a tag object."""
    return {"object": {"type": "tag", "sha": sha}}


def build_release_response() -> dict[str, object]:
    """Build a published release response for the release tag."""
    return {"tag_name": TAG, "draft": False}


def build_completed_process(
    returncode: int, stdout: str = "", stderr: str = ""
) -> subprocess.CompletedProcess[str]:
    """Build a completed gh api process result."""
    return subprocess.CompletedProcess(
        args=["gh", "api"], returncode=returncode, stdout=stdout, stderr=stderr
    )


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """Write a pyproject.toml with the release's project version."""
    path = tmp_path / "pyproject.toml"
    path.write_text(f'[project]\nversion = "{RELEASE}"\n')

    return path
