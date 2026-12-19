from __future__ import annotations

import os
import re
import sys
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass

VERSION_PATTERN = re.compile(
    r"(?P<base>(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*))"
    r"(?:-[0-9A-Za-z]+(?:\.[0-9A-Za-z]+)*)?"
    r"(?:\+[0-9A-Za-z]+(?:\.[0-9A-Za-z]+)*)?"
)
PYPROJECT = "pyproject.toml"
EVENT_NAME = "GITHUB_EVENT_NAME"
EVENT_REF = "GITHUB_REF"
EVENT_REF_NAME = "GITHUB_REF_NAME"
EVENT_REF_TYPE = "GITHUB_REF_TYPE"
ASKED_VERSION = "ASKED"
OUTPUT_PATH = "GITHUB_OUTPUT"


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


def validate_version(version: str, project: str) -> None:
    """Check the release version matches the supported format and project base."""
    if not is_clean(version):
        raise ReleaseValidationError(f"Unsupported release version: {version!r}")
    if not is_clean(project):
        raise ReleaseValidationError("pyproject.toml has an unsupported project version")

    version_match = VERSION_PATTERN.fullmatch(version)
    project_match = VERSION_PATTERN.fullmatch(project)
    if version_match is None:
        raise ReleaseValidationError(f"Unsupported release version: {version!r}")
    if project_match is None:
        raise ReleaseValidationError("pyproject.toml has an unsupported project version")
    if version_match.group("base") != project_match.group("base"):
        raise ReleaseValidationError(f"The release {version} does not match pyproject.toml {project}")


def read_project_version(path: str | os.PathLike[str] = PYPROJECT) -> str:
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
    )


def write_version_output(path: str | os.PathLike[str], version: str) -> None:
    """Append the release version to the workflow output file."""
    with open(path, "a", encoding="utf-8") as output:
        output.write(f"version={version}\n")


def main(
    environment: Mapping[str, str] = os.environ,
    project_path: str | os.PathLike[str] = PYPROJECT,
) -> int:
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


if __name__ == "__main__":
    raise SystemExit(main())
