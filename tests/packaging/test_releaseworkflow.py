from dataclasses import replace
from pathlib import Path

import pytest
import yaml

from tests.support.release_fakes import REPOSITORY
from tools.packaging import version

WORKFLOW = Path(__file__).resolve().parents[2] / ".github/workflows/release.yml"
DEFAULT_REQUEST = version.ReleaseRequest(
    event_name="workflow_dispatch",
    ref="refs/heads/main",
    ref_name="main",
    ref_type="branch",
    asked_version="1.4.2",
    project_version="1.4.2",
)


def _workflow() -> dict:
    return yaml.safe_load(WORKFLOW.read_text())


def _jobs() -> dict:
    return _workflow()["jobs"]


def _request(**changes: str) -> version.ReleaseRequest:
    return replace(DEFAULT_REQUEST, **changes)


def _environment(output: Path, **changes: str) -> dict[str, str]:
    environment = {
        version.EVENT_NAME: "workflow_dispatch",
        version.EVENT_REF: "refs/heads/main",
        version.EVENT_REF_NAME: "main",
        version.EVENT_REF_TYPE: "branch",
        version.ASKED_VERSION: "2.3.4",
        version.OUTPUT_PATH: str(output),
    }
    environment.update(changes)

    return environment


def test_local_installers_default_to_the_release_repository() -> None:
    """Keep the local installer and release workflow on the same repository."""
    makefile = WORKFLOW.parents[2] / "Makefile"
    download = f"https://github.com/{REPOSITORY}/releases/download/v$(VERSION)"

    assert f"export FREEFALL_SETUP_URL ?= {download}" in makefile.read_text().splitlines()


def test_the_release_workflow_verifies_the_assets_before_drafting() -> None:
    jobs = _jobs()
    verify = jobs["verify"]

    assert verify["runs-on"] == "macos-15"
    assert {"app", "engine"}.issubset(verify["needs"])
    assert verify["env"]["FREEFALL_SIGN_IDENTITY"] == "${{ needs.app.outputs.identity }}"
    assert "verification.py" in str(verify["steps"]) and "--require-signed" in str(verify["steps"])
    assert jobs["app"]["outputs"]["identity"] == "${{ steps.identity.outputs.identity }}"

    assert "verify" in jobs["draft"]["needs"]
    assert "build_manifest.py" not in str(jobs["draft"]["steps"])
    assert jobs["draft"]["steps"][-1]["name"] == "Make the draft"
    assert "--draft" in jobs["draft"]["steps"][-1]["run"]
    assert "release" in str(jobs["draft"]["steps"])


def test_the_version_job_runs_the_standalone_validation_module() -> None:
    step = next(step for step in _jobs()["version"]["steps"] if step.get("id") == "read")

    assert step["run"] == "python3 tools/packaging/version.py"
    assert step["env"]["ASKED"] == "${{ inputs.version }}"


def test_a_manual_release_matching_pyproject_is_accepted() -> None:
    request = _request(project_version="2.3.4", asked_version="2.3.4")

    assert version.validate_release(request) == "2.3.4"


def test_a_release_for_another_version_is_refused() -> None:
    request = _request(project_version="2.3.4", asked_version="9.9.9")

    with pytest.raises(version.ReleaseValidationError, match="does not match pyproject.toml"):
        version.validate_release(request)


def test_the_project_version_is_read_with_tomllib(tmp_path: Path) -> None:
    project = tmp_path / "pyproject.toml"
    project.write_text('[project]\nversion = "2.3.4"\n')

    assert version.read_project_version(project) == "2.3.4"


@pytest.mark.parametrize("asked_version", ["1.4.2\n", "1.4.2\r", "1.4.2\nversion=9.9.9"])
def test_a_manual_release_with_a_newline_is_refused(asked_version: str) -> None:
    request = _request(asked_version=asked_version)

    with pytest.raises(version.ReleaseValidationError):
        version.validate_release(request)


@pytest.mark.parametrize(
    "asked_version",
    [
        "1.4.2-rc/../../x",
        "1.4.2-rc;rm",
        "1.4.2-$(id)",
        "1.4.2-rc 1",
        "1.4.2-.rc",
        "1.4.2-rc..1",
        "01.4.2",
    ],
)
def test_unsafe_version_suffixes_are_refused(asked_version: str) -> None:
    with pytest.raises(version.ReleaseValidationError):
        version.validate_release(_request(asked_version=asked_version))


@pytest.mark.parametrize("asked_version", ["1.4.2-rc.1", "1.4.2+build.5", "1.4.2-rc.1+build.5"])
def test_a_safe_version_suffix_is_accepted(asked_version: str) -> None:
    request = _request(asked_version=asked_version)

    assert version.validate_release(request) == asked_version


def test_a_tag_push_for_the_project_version_is_accepted() -> None:
    request = _request(
        event_name="push",
        ref="refs/tags/v1.4.2",
        ref_name="v1.4.2",
        ref_type="tag",
        asked_version="",
    )

    assert version.validate_release(request) == "1.4.2"


@pytest.mark.parametrize(
    "ref_name",
    ["1.4.2", "release-1.4.2", "v1.4.3", "v1.4.2/extra", "v1.4.2\n"],
)
def test_an_unsupported_tag_is_refused(ref_name: str) -> None:
    request = _request(
        event_name="push",
        ref=f"refs/tags/{ref_name}",
        ref_name=ref_name,
        ref_type="tag",
        asked_version="",
    )

    with pytest.raises(version.ReleaseValidationError):
        version.validate_release(request)


def test_a_manual_release_on_the_matching_tag_is_accepted() -> None:
    request = _request(
        ref="refs/tags/v1.4.2",
        ref_name="v1.4.2",
        ref_type="tag",
    )

    assert version.validate_release(request) == "1.4.2"


@pytest.mark.parametrize(
    ("ref", "ref_name", "ref_type"),
    [
        ("refs/heads/feature", "feature", "branch"),
        ("refs/tags/v9.9.9", "v9.9.9", "tag"),
        ("refs/heads/main", "main", "tag"),
    ],
)
def test_a_manual_release_outside_main_or_the_matching_tag_is_refused(
    ref: str, ref_name: str, ref_type: str
) -> None:
    request = _request(ref=ref, ref_name=ref_name, ref_type=ref_type)

    with pytest.raises(version.ReleaseValidationError):
        version.validate_release(request)


def test_the_version_check_writes_the_accepted_version_to_github_output(tmp_path: Path) -> None:
    project = tmp_path / "pyproject.toml"
    project.write_text('[project]\nversion = "2.3.4"\n')
    output = tmp_path / "github_output"
    output.write_text("")
    environment = _environment(output)

    status = version.main(environment, project)

    assert status == 0
    assert output.read_text() == "version=2.3.4\n"


def test_the_version_check_reports_a_refused_version_as_a_workflow_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    project = tmp_path / "pyproject.toml"
    project.write_text('[project]\nversion = "2.3.4"\n')
    output = tmp_path / "github_output"
    output.write_text("")
    environment = _environment(output, **{version.ASKED_VERSION: "9.9.9"})

    status = version.main(environment, project)

    assert status == 1
    assert output.read_text() == ""
    assert capsys.readouterr().err == "::error::The release 9.9.9 does not match pyproject.toml 2.3.4\n"


def test_preflight_depends_on_the_three_reusable_workflows() -> None:
    jobs = _jobs()
    preflight = jobs["preflight"]

    assert "version" in preflight["needs"]
    for name in ("python", "swift", "quality"):
        assert jobs[name]["uses"] == f"./.github/workflows/{name}.yml"
        assert name in preflight["needs"]
        assert "secrets" not in jobs[name]


def test_the_app_cache_key_matches_the_swift_toolchain_and_resources() -> None:
    steps = _jobs()["app"]["steps"]
    toolchain = next(step for step in steps if step.get("id") == "toolchain")
    cache = next(step for step in steps if step.get("uses", "").startswith("actions/cache@"))
    swift = yaml.safe_load((WORKFLOW.parent / "swift.yml").read_text())
    swift_toolchain = next(step for step in swift["jobs"]["test"]["steps"] if step.get("id") == "toolchain")

    assert toolchain["run"] == swift_toolchain["run"]
    key = cache["with"]["key"]
    assert "${{ steps.toolchain.outputs.id }}" in key
    assert "'clients/macos/Resources/**'" in key
    assert "${{ steps.toolchain.outputs.id }}" in cache["with"]["restore-keys"]


def test_every_checkout_disables_persisted_credentials() -> None:
    checkouts = [
        step
        for job in _jobs().values()
        for step in job.get("steps", [])
        if step.get("uses", "").startswith("actions/checkout@")
    ]

    assert len(checkouts) == 6
    assert all(step.get("with", {}).get("persist-credentials") is False for step in checkouts)


def test_only_the_draft_job_can_write_contents() -> None:
    workflow = _workflow()
    jobs = _jobs()

    assert workflow["permissions"]["contents"] == "read"
    writers = [name for name, job in jobs.items() if job.get("permissions", {}).get("contents") == "write"]
    assert writers == ["draft"]


def test_the_draft_targets_the_exact_commit_as_a_draft() -> None:
    step = _jobs()["draft"]["steps"][-1]
    script = step["run"]

    assert step["env"]["GITHUB_SHA"] == "${{ github.sha }}"
    assert "gh release create" in script
    assert "--draft" in script
    assert '--target "$GITHUB_SHA"' in script
    assert "--latest" not in script


@pytest.mark.parametrize(("workflow", "job"), [("swift.yml", "test"), ("release.yml", "app")])
def test_compiled_modules_are_restored_only_at_the_same_workspace(workflow: str, job: str) -> None:
    jobs = yaml.safe_load((WORKFLOW.parent / workflow).read_text())["jobs"]
    steps = jobs[job]["steps"]
    cache = next(step["with"] for step in steps if step.get("with", {}).get("path") == "clients/macos/.build")

    assert "${{ github.workspace }}" in cache["key"]
    for prefix in cache["restore-keys"].splitlines():
        assert "${{ github.workspace }}" in prefix
        assert cache["key"].startswith(prefix)
