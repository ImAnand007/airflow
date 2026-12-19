import hashlib
import json
import shlex
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

from tests.support.entitlement_fakes import ENTITLEMENTS_XML
from tools.packaging import archives, verification

RELEASE = "0.2.0"
RUNTIME = "runtime-0f0f0f0f0f0f-macos-arm64.tar.xz"
CORE = "core-0.2.0.tar.xz"
DMG = "Freefall-0.2.0.dmg"
IDENTITY = "Developer ID Application: Example (TEAM123456)"
MODEL_URL = "https://github.com/owner/repo/releases/download/models-v1/selector-aaaaaaaa.tar.xz"
MACHO = b"\xcf\xfa\xed\xfe" + b"runtime"


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _item(identifier: str, url: str, path: Path) -> dict[str, object]:
    return {"id": identifier, "kind": "archive", "url": url, "sha256": _digest(path),
            "bytes": path.stat().st_size, "unpack_to": identifier, "required": True,
            "title": {"es": "x", "en": "x"}}


def _model_item() -> dict[str, object]:
    return {"id": "models/selector", "kind": "archive", "url": MODEL_URL, "sha256": "b" * 64,
            "bytes": 4096, "unpack_to": "models/selector", "required": True,
            "title": {"es": "x", "en": "x"}}


def _manifest(root: Path, release: str = RELEASE) -> dict[str, object]:
    items = [_item("runtime", RUNTIME, root / RUNTIME), _item("core", CORE, root / CORE), _model_item()]
    return {"version": 1, "release": release, "items": items}


def _tamper(root: Path, change: Callable[[dict[str, object]], None]) -> None:
    document = _manifest(root)
    change(document)
    (root / verification.MANIFEST).write_text(json.dumps(document))


def _write_checksums(root: Path, names: tuple[str, ...] = (verification.MANIFEST, RUNTIME, CORE, DMG)) -> None:
    lines = [f"{_digest(root / name)}  {name}" for name in names]
    (root / verification.CHECKSUMS).write_text("\n".join(lines) + "\n")


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    source = tmp_path / ".runtime-source"
    (source / "bin").mkdir(parents=True)
    (source / "bin" / "python3.12").write_bytes(MACHO)
    archives.build_archive(str(source), str(tmp_path / RUNTIME))
    shutil.rmtree(source)
    (tmp_path / CORE).write_bytes(b"core")
    (tmp_path / DMG).write_bytes(b"dmg")
    (tmp_path / verification.MANIFEST).write_text(json.dumps(_manifest(tmp_path)))
    _write_checksums(tmp_path)

    return tmp_path


class FakeRunner:
    def __init__(self) -> None:
        self.commands: list[list[str]] = []
        self.authority = IDENTITY
        self.team = "TEAM123456"
        self.refuse = ""

    def __call__(self, command: list[str], **_kwargs: object) -> subprocess.CompletedProcess:
        self.commands.append(list(command))
        if command[0] == verification.CODESIGN and "-dvvv" in command:
            printed = f"flags=0x10000(runtime)\nAuthority={self.authority}\nTeamIdentifier={self.team}\n"
            return subprocess.CompletedProcess(command, 0, printed, "")

        refused = bool(self.refuse) and self.refuse in " ".join(command)
        return subprocess.CompletedProcess(command, 1 if refused else 0, "" if refused else ENTITLEMENTS_XML,
                                          "refused" if refused else "")


def _problems(folder: Path) -> list[str]:
    return verification.release_problems(str(folder), RELEASE)


def test_a_release_whose_manifest_and_checksums_match_passes(folder: Path) -> None:
    assert _problems(folder) == []


def test_a_manifest_digest_that_does_not_match_the_file_is_refused(folder: Path) -> None:
    _tamper(folder, lambda document: document["items"][0].update({"sha256": "c" * 64}))

    assert any("sha256" in problem for problem in _problems(folder))


def test_a_manifest_size_that_does_not_match_the_file_is_refused(folder: Path) -> None:
    _tamper(folder, lambda document: document["items"][0].update({"bytes": 1}))

    assert any("bytes" in problem for problem in _problems(folder))


def test_a_manifest_for_another_release_is_refused(folder: Path) -> None:
    _tamper(folder, lambda document: document.update({"release": "0.2.1"}))

    assert any("0.2.1" in problem for problem in _problems(folder))


def test_a_manifest_that_does_not_list_the_runtime_archive_is_refused(folder: Path) -> None:
    _tamper(folder, lambda document: document.update({"items": document["items"][1:]}))

    assert any("runtime archive" in problem for problem in _problems(folder))


def test_a_missing_manifest_is_refused(folder: Path) -> None:
    (folder / verification.MANIFEST).unlink()

    assert any(verification.MANIFEST in problem for problem in _problems(folder))


def test_a_missing_checksum_file_is_refused(folder: Path) -> None:
    (folder / verification.CHECKSUMS).unlink()

    assert any(verification.CHECKSUMS in problem for problem in _problems(folder))


def test_a_checksum_that_does_not_match_the_file_is_refused(folder: Path) -> None:
    lines = (folder / verification.CHECKSUMS).read_text().splitlines()
    (folder / verification.CHECKSUMS).write_text("\n".join(["0" * 64 + lines[0][64:], *lines[1:]]) + "\n")

    assert any(verification.CHECKSUMS in problem for problem in _problems(folder))


def test_a_checksum_file_that_omits_the_disk_image_is_refused(folder: Path) -> None:
    _write_checksums(folder, names=(verification.MANIFEST, RUNTIME, CORE))

    assert any("disk image" in problem for problem in _problems(folder))


def test_a_folder_without_a_disk_image_named_for_the_release_is_refused(folder: Path) -> None:
    (folder / DMG).rename(folder / "Freefall-0.2.1.dmg")

    assert any("disk image" in problem for problem in _problems(folder))


def test_a_folder_with_two_disk_images_is_refused(folder: Path) -> None:
    (folder / "Freefall-0.2.0-copy.dmg").write_bytes(b"other")

    assert any("disk image" in problem for problem in _problems(folder))


def test_a_signed_notarized_release_passes_the_apple_checks(folder: Path) -> None:
    runner = FakeRunner()
    assets = verification.named_assets(str(folder), RELEASE)

    assert verification.signature_problems(assets, IDENTITY, runner) == []

    flat = " ".join(shlex.join(command) for command in runner.commands)
    assert "codesign --verify --deep --strict" in flat
    assert [verification.CODESIGN, "--verify", "--strict", assets.dmg] in runner.commands
    assert [verification.CODESIGN, "-dvvv", assets.dmg] in runner.commands
    assert sum(command[1:3] == ["stapler", "validate"] for command in runner.commands) == 2
    assert [verification.SPCTL, "--assess", "--type", "open", "--context",
            "context:primary-signature", "-v", assets.dmg] in runner.commands
    assert "hdiutil verify" in flat


def test_the_app_checks_run_between_mount_and_unmount(folder: Path) -> None:
    runner = FakeRunner()

    verification.signature_problems(verification.named_assets(str(folder), RELEASE), IDENTITY, runner)

    flat = [shlex.join(command) for command in runner.commands]
    attached = next(index for index, line in enumerate(flat) if "hdiutil attach" in line)
    verified = next(index for index, line in enumerate(flat) if "codesign --verify --deep" in line)
    detached = next(index for index, line in enumerate(flat) if "hdiutil detach" in line)
    assert attached < verified < detached


def test_an_app_signed_by_another_identity_is_refused(folder: Path) -> None:
    runner = FakeRunner()
    runner.authority = "Developer ID Application: Other (OTHER12345)"
    runner.team = "OTHER12345"

    problems = verification.signature_problems(verification.named_assets(str(folder), RELEASE), IDENTITY, runner)

    assert any("not " + IDENTITY in problem for problem in problems)


def test_the_leaf_authority_is_read_and_not_the_chain() -> None:
    description = (f"Authority={IDENTITY}\nAuthority=Developer ID Certification Authority\n"
                   "TeamIdentifier=TEAM123456\n")

    assert verification.identity_problems(IDENTITY, description) == []


def test_an_app_without_a_team_identifier_is_refused() -> None:
    assert verification.identity_problems(IDENTITY, f"Authority={IDENTITY}\n") != []


def test_a_refused_signature_check_is_refused(folder: Path) -> None:
    runner = FakeRunner()
    runner.refuse = "--verify"

    problems = verification.signature_problems(verification.named_assets(str(folder), RELEASE), IDENTITY, runner)

    assert any("codesign --verify" in problem for problem in problems)


def test_a_refused_gatekeeper_check_is_refused(folder: Path) -> None:
    runner = FakeRunner()
    runner.refuse = "spctl"

    problems = verification.signature_problems(verification.named_assets(str(folder), RELEASE), IDENTITY, runner)

    assert any("spctl" in problem for problem in problems)
    assert not any("attach" in command for command in runner.commands)


def test_a_refused_ticket_check_is_refused(folder: Path) -> None:
    runner = FakeRunner()
    runner.refuse = "stapler"

    problems = verification.signature_problems(verification.named_assets(str(folder), RELEASE), IDENTITY, runner)

    assert any("stapler" in problem for problem in problems)


def test_a_failed_mount_is_reported_without_attempting_to_unmount(folder: Path) -> None:
    runner = FakeRunner()
    runner.refuse = "hdiutil attach"

    problems = verification.signature_problems(verification.named_assets(str(folder), RELEASE), IDENTITY, runner)

    assert any("hdiutil attach" in problem for problem in problems)
    assert not any("hdiutil detach" in shlex.join(command) for command in runner.commands)


def test_the_image_is_unmounted_if_an_app_check_raises(folder: Path) -> None:
    class RaisingRunner(FakeRunner):
        def __call__(self, command: list[str], **kwargs: object) -> subprocess.CompletedProcess:
            if "--deep" in command:
                raise RuntimeError("app check failed")
            return super().__call__(command, **kwargs)

    runner = RaisingRunner()

    with pytest.raises(RuntimeError):
        verification.signature_problems(verification.named_assets(str(folder), RELEASE), IDENTITY, runner)

    assert any("hdiutil detach" in shlex.join(command) for command in runner.commands)


def test_a_failed_detach_does_not_remove_mounted_contents(folder: Path) -> None:
    class MountedRunner(FakeRunner):
        def __call__(self, command: list[str], **kwargs: object) -> subprocess.CompletedProcess:
            if command[:2] == [verification.HDIUTIL, "attach"]:
                self.mountpoint = Path(command[-1])
                (self.mountpoint / "keep").write_text("mounted content")
            return super().__call__(command, **kwargs)

    runner = MountedRunner()
    runner.refuse = "hdiutil detach"

    problems = verification.signature_problems(verification.named_assets(str(folder), RELEASE), IDENTITY, runner)

    assert any("hdiutil detach" in problem for problem in problems)
    assert (runner.mountpoint / "keep").read_text() == "mounted content"
    (runner.mountpoint / "keep").unlink()
    runner.mountpoint.rmdir()


def test_a_release_that_requires_signing_without_an_identity_is_refused(folder: Path) -> None:
    runner = FakeRunner()

    code = verification.main(["--folder", str(folder), "--release", RELEASE, "--require-signed"],
                             runner=runner, environment={})

    assert code == 1 and runner.commands == []


def test_a_manual_unsigned_build_validates_the_local_assets_without_signing(folder: Path) -> None:
    runner = FakeRunner()

    code = verification.main(["--folder", str(folder), "--release", RELEASE],
                             runner=runner, environment={})

    assert code == 0 and runner.commands == []


def test_a_signed_release_passes_verification(folder: Path) -> None:
    code = verification.main(["--folder", str(folder), "--release", RELEASE, "--require-signed"],
                             runner=FakeRunner(), environment={"FREEFALL_SIGN_IDENTITY": IDENTITY})

    assert code == 0
