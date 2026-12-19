from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tomllib
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import TypeGuard

VERSION_PATTERN = re.compile(
    r"(?P<base>(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*))"
    r"(?:-[0-9A-Za-z]+(?:\.[0-9A-Za-z]+)*)?"
    r"(?:\+[0-9A-Za-z]+(?:\.[0-9A-Za-z]+)*)?"
)
COMMIT_SHA_PATTERN = re.compile(r"[0-9a-f]{40}")
REPOSITORY_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_-][A-Za-z0-9_.-]*")
RELEASE_LISTING_PATTERN = re.compile(r"repos/[^/]+/[^/]+/releases(?:\?.*)?")
PYPROJECT = "pyproject.toml"
EVENT_NAME = "GITHUB_EVENT_NAME"
EVENT_REF = "GITHUB_REF"
EVENT_REF_NAME = "GITHUB_REF_NAME"
EVENT_REF_TYPE = "GITHUB_REF_TYPE"
COMMIT_SHA = "GITHUB_SHA"
REPOSITORY = "GITHUB_REPOSITORY"
ASKED_VERSION = "ASKED"
OUTPUT_PATH = "GITHUB_OUTPUT"
RELEASE_LISTING_PAGE_SIZE = 100
MAX_TAG_DEPTH = 4
GitHubLookup = Callable[[str], object | None]
Runner = Callable[..., subprocess.CompletedProcess[str]]
PathLike = str | os.PathLike[str]


class ReleaseValidationError(ValueError):
    pass


@dataclass(frozen=True)
class ReleaseRequest:
    event_name: str
    ref: str
    ref_name: str
    ref_type: str
    asked_version: str
    project_version: str
    commit_sha: str = ""


def is_clean(text: str) -> bool:
    """Whether the text is non-empty and fits on one line."""
    return bool(text) and "\n" not in text and "\r" not in text


def validate_release(request: ReleaseRequest) -> str:
    """Validate the event and project version and return the release version."""
    release = release_version(request)
    validate_version(release, request.project_version)

    return release


def release_version(request: ReleaseRequest) -> str:
    """The version the triggering event asks to release."""
    references = (request.ref, request.ref_name, request.ref_type)
    if not all(is_clean(part) for part in references):
        raise ReleaseValidationError("The event reference is malformed")
    if request.event_name == "push":
        return pushed_version(request)
    if request.event_name == "workflow_dispatch":
        return dispatched_version(request)
    raise ReleaseValidationError("Only tag pushes and manual dispatches can release")


def pushed_version(request: ReleaseRequest) -> str:
    """The version named by a tag push."""
    if (
        request.ref_type != "tag"
        or request.ref != f"refs/tags/{request.ref_name}"
        or not request.ref_name.startswith("v")
    ):
        raise ReleaseValidationError("A push release must come from a v<version> tag")
    return request.ref_name[1:]


def dispatched_version(request: ReleaseRequest) -> str:
    """The version asked by a manual dispatch on main or the matching tag."""
    if not is_clean(request.asked_version):
        raise ReleaseValidationError("A manual release needs a single-line version")

    is_main = request.ref == "refs/heads/main" and request.ref_type == "branch"
    is_matching_tag = request.ref == f"refs/tags/v{request.asked_version}" and request.ref_type == "tag"
    if not is_main and not is_matching_tag:
        raise ReleaseValidationError("A manual release must run on main or on the matching v<version> tag")
    return request.asked_version


def is_commit_sha(value: object) -> TypeGuard[str]:
    """Whether the value is a full lowercase hexadecimal commit sha."""
    return isinstance(value, str) and COMMIT_SHA_PATTERN.fullmatch(value) is not None


def release_guard_problems(request: ReleaseRequest, tag_commit: str | None, release_exists: bool) -> list[str]:
    """Everything that makes the requested tag or release unsafe for the commit."""
    release = release_version(request)
    if not is_commit_sha(request.commit_sha):
        return ["The release guard needs the exact 40-character commit sha"]
    problems: list[str] = []
    if tag_commit is None:
        problems.append(f"The tag v{release} does not exist")
    elif tag_commit != request.commit_sha:
        problems.append(f"The tag v{release} points to another commit, not {request.commit_sha}")
    if release_exists:
        problems.append(f"The release v{release} already exists")
    return problems


def read_git_object(response: object) -> tuple[str, str]:
    """Read and validate the object type and sha of a Git reference response."""
    target = response.get("object") if isinstance(response, dict) else None
    object_type = target.get("type") if isinstance(target, dict) else None
    object_sha = target.get("sha") if isinstance(target, dict) else None
    if not isinstance(object_type, str) or not is_commit_sha(object_sha):
        raise ReleaseValidationError("Could not read the tag object from GitHub")
    return object_type, object_sha


def peel_tag_commit(repository: str, object_type: str, object_sha: str, github: GitHubLookup) -> str:
    """Resolve an annotated tag chain to the commit it ultimately points at."""
    for _ in range(MAX_TAG_DEPTH):
        if object_type == "commit":
            return object_sha
        if object_type != "tag":
            raise ReleaseValidationError("The release tag does not point to a commit")
        object_type, object_sha = read_git_object(github(f"repos/{repository}/git/tags/{object_sha}"))
    raise ReleaseValidationError("The release tag is nested too deeply")


def read_tag_commit(repository: str, tag: str, github: GitHubLookup) -> str | None:
    """The commit a tag points to, or None when the tag does not exist."""
    reference = github(f"repos/{repository}/git/ref/tags/{tag}")
    if reference is None:
        return None
    object_type, object_sha = read_git_object(reference)
    return peel_tag_commit(repository, object_type, object_sha, github)


def read_release_exists(repository: str, tag: str, github: GitHubLookup) -> bool:
    """Whether a published release or a draft release already exists for the tag."""
    response = github(f"repos/{repository}/releases/tags/{tag}")
    if response is not None:
        if not isinstance(response, dict) or response.get("tag_name") != tag:
            raise ReleaseValidationError(f"Could not read the release {tag} from GitHub")
        return True
    endpoint = f"repos/{repository}/releases?per_page={RELEASE_LISTING_PAGE_SIZE}"
    releases = github(endpoint)
    if not isinstance(releases, list):
        raise ReleaseValidationError("Could not read the release list from GitHub")
    for release in releases:
        if not isinstance(release, dict) or not isinstance(release.get("tag_name"), str):
            raise ReleaseValidationError("Could not read the release list from GitHub")
        if release["tag_name"] == tag:
            return True
    return False


def parse_release_pages(output: str) -> list[object]:
    """Parse concatenated JSON pages from a paginated release listing."""
    if not output.strip():
        raise ValueError("empty release listing")
    decoder = json.JSONDecoder()
    releases: list[object] = []
    offset = 0
    while offset < len(output):
        while offset < len(output) and output[offset].isspace():
            offset += 1
        if offset >= len(output):
            break
        page, offset = decoder.raw_decode(output, offset)
        if not isinstance(page, list) or any(isinstance(item, list) for item in page):
            raise ValueError("release page is not a list")
        releases.extend(page)
    return releases


def github_metadata(endpoint: str, run: Runner = subprocess.run) -> object | None:
    """Read tag or release metadata through the workflow's GitHub CLI."""
    command = ["gh", "api"]
    if RELEASE_LISTING_PATTERN.fullmatch(endpoint) is not None:
        command.append("--paginate")
    command.append(endpoint)
    try:
        result = run(command, check=False, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError) as error:
        raise ReleaseValidationError(f"Could not read GitHub metadata for {endpoint}") from error

    if result.returncode != 0:
        if "HTTP 404" in result.stderr and RELEASE_LISTING_PATTERN.fullmatch(endpoint) is None:
            return None
        raise ReleaseValidationError(f"Could not read GitHub metadata for {endpoint}")
    try:
        if RELEASE_LISTING_PATTERN.fullmatch(endpoint) is not None:
            return parse_release_pages(result.stdout)
        return json.loads(result.stdout)
    except ValueError as error:
        raise ReleaseValidationError(f"Could not read GitHub metadata for {endpoint}") from error


def check_remote_release(environment: Mapping[str, str], project_version: str, github: GitHubLookup) -> str:
    """Validate the event and its remote tag and release before a build starts."""
    repository = environment.get(REPOSITORY, "")
    if REPOSITORY_PATTERN.fullmatch(repository) is None:
        raise ReleaseValidationError("The release guard needs a valid GITHUB_REPOSITORY")

    request = release_request(environment, project_version)
    release = validate_release(request)
    if not is_commit_sha(request.commit_sha):
        raise ReleaseValidationError("The release guard needs the exact 40-character commit sha")
    tag = f"v{release}"
    tag_commit = read_tag_commit(repository, tag, github)
    problems = release_guard_problems(request, tag_commit, False)
    if not problems and read_release_exists(repository, tag, github):
        problems = release_guard_problems(request, tag_commit, True)
    if problems:
        raise ReleaseValidationError("; ".join(problems))
    return release


def validate_version(version: str, project: str) -> None:
    """Check the release version matches the supported format and project base."""
    version_match = VERSION_PATTERN.fullmatch(version) if is_clean(version) else None
    project_match = VERSION_PATTERN.fullmatch(project) if is_clean(project) else None
    if version_match is None:
        raise ReleaseValidationError(f"Unsupported release version: {version!r}")
    if project_match is None:
        raise ReleaseValidationError("pyproject.toml has an unsupported project version")
    if version_match.group("base") != project_match.group("base"):
        raise ReleaseValidationError(f"The release {version} does not match pyproject.toml {project}")


def read_project_version(path: PathLike = PYPROJECT) -> str:
    """Read the project version from pyproject.toml."""
    with open(path, "rb") as file:
        document = tomllib.load(file)
    return str(document["project"]["version"])


def release_request(environment: Mapping[str, str], project_version: str) -> ReleaseRequest:
    """Build a release request from the workflow environment."""
    return ReleaseRequest(
        event_name=environment.get(EVENT_NAME, ""),
        ref=environment.get(EVENT_REF, ""),
        ref_name=environment.get(EVENT_REF_NAME, ""),
        ref_type=environment.get(EVENT_REF_TYPE, ""),
        asked_version=environment.get(ASKED_VERSION, ""),
        project_version=project_version,
        commit_sha=environment.get(COMMIT_SHA, ""),
    )


def write_version_output(path: PathLike, version: str) -> None:
    """Append the release version to the workflow output file."""
    with open(path, "a", encoding="utf-8") as output:
        output.write(f"version={version}\n")


def main(environment: Mapping[str, str] = os.environ, project_path: PathLike = PYPROJECT) -> int:
    """Validate the release event and write its version to GITHUB_OUTPUT."""
    try:
        project_version = read_project_version(project_path)
        request = release_request(environment, project_version)
        release = validate_release(request)
        write_version_output(environment[OUTPUT_PATH], release)
    except ReleaseValidationError as error:
        print(f"::error::{error}", file=sys.stderr)
        return 1
    return 0


def guard_main(
    environment: Mapping[str, str] = os.environ,
    project_path: PathLike = PYPROJECT,
    github: GitHubLookup = github_metadata,
) -> int:
    """Refuse to release an old tag or an existing release for another commit."""
    try:
        check_remote_release(environment, read_project_version(project_path), github)
    except ReleaseValidationError as error:
        print(f"::error::{error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    if sys.argv[1:] == ["--guard"]:
        raise SystemExit(guard_main())
    raise SystemExit(main())
