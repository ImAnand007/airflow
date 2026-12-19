import json
from pathlib import Path

import pytest
import yaml

from tools.packaging import preflight

REPOSITORY = "owner/repo"
TAG = "models-v1"
BASE = f"https://github.com/{REPOSITORY}/releases/download/{TAG}"
REQUIRED = ("selector", "prefilter", "stt")
DIGEST = "a" * 64


def _model(name: str) -> dict[str, object]:
    return {
        "id": f"models/{name}", "kind": "archive", "title": {"es": name, "en": name},
        "url": f"{BASE}/{name}-aaaaaaaa.tar.xz", "sha256": DIGEST, "bytes": 1024,
        "unpack_to": f"models/{name}", "required": True,
    }


def _asset(name: str) -> dict[str, object]:
    return {
        "browser_download_url": _model(name)["url"], "size": 1024,
        "digest": f"sha256:{DIGEST}", "state": "uploaded",
    }


class FakeGitHub:
    def __init__(self) -> None:
        self.visibility = "public"
        self.assets = [_asset(name) for name in REQUIRED]
        self.release: dict[str, object] = {"tag_name": TAG, "draft": False, "assets": self.assets}

    def __call__(self, endpoint: str) -> object:
        if endpoint == f"repos/{REPOSITORY}":
            return {"visibility": self.visibility}

        assert endpoint == f"repos/{REPOSITORY}/releases/tags/{TAG}"

        return self.release


def _environment() -> dict[str, str]:
    return {"GITHUB_REPOSITORY": REPOSITORY, **dict.fromkeys(preflight.SIGNING_SECRETS, "true")}


def _write_release(root: Path, models: list[object]) -> None:
    (root / preflight.RELEASE_FILE).write_text(json.dumps({"tag": TAG, "items": models}))


@pytest.fixture
def root(tmp_path: Path) -> Path:
    """Build a packed catalogue without model files."""
    folder = tmp_path / "data"
    folder.mkdir()
    (folder / "models.lock.json").write_text(json.dumps({"models": dict.fromkeys(REQUIRED, {})}))
    (folder / "stt.yaml").write_text("multilingual:\n  model: mlx-community/parakeet-tdt-0.6b-v3\n")
    _write_release(tmp_path, [_model(name) for name in REQUIRED])

    return tmp_path


def _problems(root: Path) -> list[str]:
    return preflight.model_problems(str(root), preflight.read_release_document(str(root)))


def test_all_packed_models_are_required_and_published(root: Path) -> None:
    """The packed speech model replaces the public default."""
    assert {model.slug for model in preflight.required_models(str(root))} == set(REQUIRED)
    assert preflight.main(["--root", str(root)], _environment(), FakeGitHub()) == 0


@pytest.mark.parametrize("extra", [None, 1, {}, {"id": []}, {"id": {}}, _model("selector"), _model("unknown")])
def test_invalid_extra_entries_block_the_manifest(root: Path, extra: object) -> None:
    """The manifest builder copies even entries after the last required model."""
    _write_release(root, [_model(name) for name in REQUIRED] + [extra])

    assert any("items[3]" in problem for problem in _problems(root))


@pytest.mark.parametrize(("field", "invalid"), [
    ("kind", "file"), ("title", {"en": "name"}), ("title", {"es": " ", "en": "name"}),
    ("title", {"en": 1, "es": "name"}), ("bytes", 0), ("bytes", True), ("required", False),
    ("unpack_to", "models/elsewhere"), ("sha256", "invalid"), ("sha256", DIGEST + "\n"),
    ("sha256", "b" * 64), ("url", "selector-aaaaaaaa.tar.xz"), ("url", f"{BASE}/selector-aaaaaaaa.tgz"),
    ("url", f"{BASE}/prefilter-aaaaaaaa.tar.xz"), ("url", f"{BASE}/selector-other-aaaaaaaa.tar.xz"),
    ("url", f"{BASE}/extra/selector-aaaaaaaa.tar.xz"), ("url", f"{BASE}2/selector-aaaaaaaa.tar.xz"),
    ("kind", None), ("title", None),
])
def test_bad_model_fields_name_the_model(root: Path, field: str, invalid: object) -> None:
    """Reject fields that would break installation or display."""
    selector = _model("selector")
    if invalid is None:
        del selector[field]
    else:
        selector[field] = invalid
    _write_release(root, [selector, _model("prefilter"), _model("stt")])

    assert any("selector" in problem and field in problem for problem in _problems(root))


def test_missing_models_are_named(root: Path) -> None:
    """Report every missing model in one run."""
    _write_release(root, [_model("selector")])

    problems = _problems(root)

    assert all(any(name in problem for problem in problems) for name in REQUIRED[1:])


def test_missing_file_and_signing_flags_report_both_repairs(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A missing credential must not suppress the refresh command."""
    (root / preflight.RELEASE_FILE).unlink()

    assert preflight.main(["--root", str(root)], {}, FakeGitHub()) == 1
    errors = capsys.readouterr().err

    assert all(name in errors for name in preflight.SIGNING_SECRETS)
    assert "publish_models.py --tag models-v1" in errors
    assert "models.release.json" in errors


def test_only_safe_tags_reach_the_refresh_command() -> None:
    """Use the selected tag only when it is safe to copy."""
    assert "--tag models-v2" in preflight.refresh_instruction({"tag": "models-v2"})
    assert "--tag models-v1" in preflight.refresh_instruction({"tag": "bad;command"})


@pytest.mark.parametrize("name", preflight.SIGNING_SECRETS)
def test_each_signing_flag_must_be_true(name: str) -> None:
    """A false expression is a nonempty string in the runner environment."""
    environment = _environment()
    environment[name] = "false"

    assert preflight.missing_signing_secrets(environment) == [name]


@pytest.mark.parametrize("change", [
    {"state": "open"}, {"digest": None}, {"digest": "sha256:aaaaaaaa" + "b" * 56},
    {"size": 1025}, {"browser_download_url": "https://example.org/deleted"},
])
def test_each_asset_must_match_published_metadata(root: Path, change: dict[str, object]) -> None:
    """Check the entire digest even when the filename matches."""
    github = FakeGitHub()
    github.assets[-1].update(change)

    assert preflight.main(["--root", str(root)], _environment(), github) == 1


@pytest.mark.parametrize("change", [{"draft": True}, {"tag_name": "other"}, {"assets": []}, {"assets": None}])
def test_unpublished_models_block_packaging(root: Path, change: dict[str, object]) -> None:
    """Reject drafts, malformed responses and deleted archives."""
    github = FakeGitHub()
    github.release.update(change)

    assert preflight.main(["--root", str(root)], _environment(), github) == 1


def test_private_assets_cannot_be_installed(root: Path) -> None:
    """Runner access does not imply public access."""
    github = FakeGitHub()
    github.visibility = "private"

    assert preflight.main(["--root", str(root)], _environment(), github) == 1


def test_a_different_repository_cannot_supply_models(root: Path) -> None:
    """The workflow repository owns the archives even if the metadata agrees."""
    models = [_model(name) for name in REQUIRED]
    github = FakeGitHub()
    url = f"{BASE.replace(REPOSITORY, 'other/repo')}/selector-aaaaaaaa.tar.xz"
    models[0]["url"] = url
    github.assets[0]["browser_download_url"] = url
    _write_release(root, list(models))

    assert preflight.main(["--root", str(root)], _environment(), github) == 1


def test_unreachable_release_requires_refresh(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Fail closed on a missing tag or unavailable GitHub API."""
    def unavailable(endpoint: str) -> object:
        raise OSError(endpoint)

    assert preflight.main(["--root", str(root)], _environment(), unavailable) == 1
    assert "publish_models.py" in capsys.readouterr().err


def test_release_jobs_require_signing_before_drafting() -> None:
    """Only signing jobs receive credentials, and both must succeed."""
    workflow = Path(__file__).resolve().parents[1] / ".github/workflows/release.yml"
    configuration = yaml.safe_load(workflow.read_text())
    jobs = configuration["jobs"]
    gate = jobs["preflight"]

    assert gate.get("permissions", configuration["permissions"]) == {"contents": "read"}
    for name in preflight.SIGNING_SECRETS:
        assert gate["steps"][-1]["env"][name] == "${{ secrets." + name + " != '' }}"

    for job in ("app", "engine"):
        assert "preflight" in jobs[job]["needs"] and job in jobs["draft"]["needs"]
        assert "${FREEFALL_SIGN_IDENTITY:?" in str(jobs[job]["steps"])

    assert "${FREEFALL_NOTARY_PROFILE:?" in str(jobs["app"]["steps"])
    assert "--draft" in jobs["draft"]["steps"][-1]["run"]
