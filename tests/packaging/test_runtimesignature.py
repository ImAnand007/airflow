import hashlib
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.support.entitlement_fakes import ENTITLEMENTS_XML
from tools.packaging import archives, verification

RELEASE = "0.2.0"
RUNTIME = "runtime-0f0f0f0f0f0f-macos-arm64.tar.xz"
CORE = "core-0.2.0.tar.xz"
DMG = "Freefall-0.2.0.dmg"
IDENTITY = "Developer ID Application: Example (TEAM123456)"
TEAM = "TEAM123456"
MACHO = b"\xcf\xfa\xed\xfe" + b"runtime"


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _runtime_files() -> dict[str, bytes]:
    return {"bin/python3.12": MACHO, "lib/libpython.dylib": MACHO + b"lib", "notes.txt": b"notes"}


def _write_release(folder: Path, runtime_files: dict[str, bytes]) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    source = folder / ".runtime-source"
    for name, content in runtime_files.items():
        path = source / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    archives.build_archive(str(source), str(folder / RUNTIME))
    shutil.rmtree(source)
    (folder / CORE).write_bytes(b"core")
    (folder / DMG).write_bytes(b"dmg")

    def item(identifier: str, name: str) -> dict[str, object]:
        path = folder / name
        return {"id": identifier, "kind": "archive", "url": name, "sha256": _digest(path),
                "bytes": path.stat().st_size, "unpack_to": identifier, "required": True,
                "title": {"es": "x", "en": "x"}}

    manifest = {"version": 1, "release": RELEASE, "items": [item("runtime", RUNTIME), item("core", CORE)]}
    (folder / verification.MANIFEST).write_text(json.dumps(manifest))
    names = (verification.MANIFEST, RUNTIME, CORE, DMG)
    lines = [f"{_digest(folder / name)}  {name}" for name in names]
    (folder / verification.CHECKSUMS).write_text("\n".join(lines) + "\n")

    return folder


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    return _write_release(tmp_path, _runtime_files())


class FakeRunner:
    def __init__(self) -> None:
        self.commands: list[list[str]] = []
        self.authority = IDENTITY
        self.team = TEAM
        self.signers: dict[str, tuple[str, str]] = {}
        self.fail_verify_for = ""

    def __call__(self, command: list[str], **_kwargs: object) -> subprocess.CompletedProcess:
        self.commands.append(list(command))
        if command[0] == verification.CODESIGN and "-dvvv" in command:
            authority, team = self._signer(command[-1])
            printed = f"flags=0x10000(runtime)\nAuthority={authority}\nTeamIdentifier={team}\n"
            return subprocess.CompletedProcess(command, 0, printed, "")

        if command[0] == verification.CODESIGN and "--entitlements" in command:
            return subprocess.CompletedProcess(command, 0, ENTITLEMENTS_XML, "")

        if (command[0] == verification.CODESIGN and "--verify" in command
                and self.fail_verify_for and self.fail_verify_for in command[-1]):
            return subprocess.CompletedProcess(command, 1, "", "invalid signature")

        return subprocess.CompletedProcess(command, 0, "", "")

    def _signer(self, path: str) -> tuple[str, str]:
        for name, signer in self.signers.items():
            if name in path:
                return signer
        return self.authority, self.team


def _run(folder: Path, runner: FakeRunner) -> list[str]:
    return verification.signature_problems(verification.named_assets(str(folder), RELEASE), IDENTITY, runner)


def test_a_signed_release_verifies_every_runtime_macho_with_the_app_team(folder: Path) -> None:
    runner = FakeRunner()

    problems = _run(folder, runner)

    assert problems == []
    verified = [command for command in runner.commands
                if command[:4] == [verification.CODESIGN, "--verify", "--strict", "--verbose=2"]
                and "/freefall-runtime-" in command[-1]]
    assert len(verified) == 2
    assert {Path(command[-1]).name for command in verified} == {"python3.12", "libpython.dylib"}
    assert not any("notes.txt" in command[-1] for command in runner.commands)
    assert all(not Path(command[-1]).exists() for command in verified)


def test_a_runtime_binary_signed_by_another_identity_is_refused(folder: Path) -> None:
    runner = FakeRunner()
    runner.signers["libpython.dylib"] = ("Developer ID Application: Other (OTHER12345)", "OTHER12345")

    problems = _run(folder, runner)

    assert any("libpython.dylib" in problem and "not " + IDENTITY in problem for problem in problems)


def test_a_runtime_binary_signed_for_another_team_is_refused(folder: Path) -> None:
    runner = FakeRunner()
    runner.signers["libpython.dylib"] = (IDENTITY, "OTHER12345")

    problems = _run(folder, runner)

    assert any("libpython.dylib" in problem and "OTHER12345" in problem and TEAM in problem
               for problem in problems)


def test_a_runtime_binary_that_fails_strict_verification_is_refused(folder: Path) -> None:
    runner = FakeRunner()
    runner.fail_verify_for = "libpython.dylib"

    problems = _run(folder, runner)

    assert any("libpython.dylib" in problem and "codesign --verify --strict" in problem for problem in problems)


def test_a_runtime_binary_without_a_team_identifier_is_refused(folder: Path) -> None:
    runner = FakeRunner()
    runner.signers["libpython.dylib"] = (IDENTITY, "")

    problems = _run(folder, runner)

    assert any("libpython.dylib" in problem and "team" in problem for problem in problems)


def test_a_signed_release_with_a_malformed_runtime_archive_is_refused(folder: Path) -> None:
    (folder / RUNTIME).write_bytes(b"runtime")
    runner = FakeRunner()

    problems = _run(folder, runner)

    assert any("runtime archive" in problem for problem in problems)
    assert not any("/freefall-runtime-" in command[-1] for command in runner.commands)


def test_a_signed_release_fails_when_a_runtime_binary_is_not_validly_signed(folder: Path) -> None:
    runner = FakeRunner()
    runner.fail_verify_for = "python3.12"

    code = verification.main(["--folder", str(folder), "--release", RELEASE, "--require-signed"],
                             runner=runner, environment={"FREEFALL_SIGN_IDENTITY": IDENTITY})

    assert code == 1


def test_an_unsigned_local_archive_does_not_run_the_runtime_signature_checks(tmp_path: Path) -> None:
    folder = _write_release(tmp_path, {"notes.txt": b"notes"})
    runner = FakeRunner()

    code = verification.main(["--folder", str(folder), "--release", RELEASE],
                             runner=runner, environment={})

    assert code == 0 and runner.commands == []
