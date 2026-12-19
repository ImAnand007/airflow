import hashlib
import json
import plistlib
import shutil
import subprocess
from pathlib import Path

from tools.packaging import archives, entitlement_checks, verification

RELEASE = "0.2.0"
RUNTIME = "runtime-0f0f0f0f0f0f-macos-arm64.tar.xz"
CORE = "core-0.2.0.tar.xz"
DMG = "Freefall-0.2.0.dmg"
IDENTITY = "Developer ID Application: Example (TEAM123456)"
TEAM = "TEAM123456"
MACHO = b"\xcf\xfa\xed\xfe" + b"runtime"
APP_ENTITLEMENTS = {"com.apple.security.device.audio-input": True,
                    "com.apple.security.automation.apple-events": True}
RUNTIME_ENTITLEMENTS = {"com.apple.security.device.audio-input": True,
                        "com.apple.security.cs.disable-library-validation": True,
                        "com.apple.security.cs.allow-jit": True,
                        "com.apple.security.cs.allow-unsigned-executable-memory": True}


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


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


def _runtime_files() -> dict[str, bytes]:
    return {"bin/python3.12": MACHO, "lib/libpython.dylib": MACHO + b"lib", "notes.txt": b"notes"}


class FakeRunner:
    def __init__(self) -> None:
        self.commands: list[list[str]] = []
        self.authority = IDENTITY
        self.team = TEAM
        self.app_flags = "0x10000(runtime)"
        self.interpreter_flags = "0x10000(runtime)"
        self.library_flags = "0x10000(runtime)"
        self.app_entitlements: object = dict(APP_ENTITLEMENTS)
        self.interpreter_entitlements: object = dict(RUNTIME_ENTITLEMENTS)
        self.entitlements_returncode = 0
        self.entitlement_requests: list[str] = []

    def __call__(self, command: list[str], **_kwargs: object) -> subprocess.CompletedProcess:
        self.commands.append(list(command))
        if command[0] == verification.CODESIGN and "-dvvv" in command:
            flags = self._flags_for(command[-1])
            printed = (f"CodeDirectory v=20500 size=1 flags={flags} hashes=1\n"
                       f"Authority={self.authority}\nTeamIdentifier={self.team}\n")
            return subprocess.CompletedProcess(command, 0, printed, "")

        if command[0] == verification.CODESIGN and "--entitlements" in command:
            return self._entitlements(command)

        return subprocess.CompletedProcess(command, 0, "", "")

    def _flags_for(self, path: str) -> str:
        if path.endswith(verification.APP_NAME):
            return self.app_flags
        if path.endswith("python3.12"):
            return self.interpreter_flags
        return self.library_flags

    def _entitlements(self, command: list[str]) -> subprocess.CompletedProcess:
        path = command[-1]
        self.entitlement_requests.append(path)
        if self.entitlements_returncode != 0:
            return subprocess.CompletedProcess(command, self.entitlements_returncode, "", "refused")

        value = self.app_entitlements if path.endswith(verification.APP_NAME) else self.interpreter_entitlements
        output = value if isinstance(value, str) else plistlib.dumps(value).decode()

        return subprocess.CompletedProcess(command, 0, output, "")


def _run(folder: Path, runner: FakeRunner) -> list[str]:
    return verification.signature_problems(verification.named_assets(str(folder), RELEASE), IDENTITY, runner)


def test_a_signed_release_checks_the_app_and_interpreter_but_not_libraries(tmp_path: Path) -> None:
    folder = _write_release(tmp_path, _runtime_files())
    runner = FakeRunner()

    problems = _run(folder, runner)

    assert problems == []
    assert any(path.endswith(verification.APP_NAME) for path in runner.entitlement_requests)
    assert any(path.endswith("bin/python3.12") for path in runner.entitlement_requests)
    assert not any("libpython.dylib" in path for path in runner.entitlement_requests)


def test_an_app_without_the_hardened_runtime_is_refused(tmp_path: Path) -> None:
    folder = _write_release(tmp_path, _runtime_files())
    runner = FakeRunner()
    runner.app_flags = "0x2(adhoc)"

    problems = _run(folder, runner)

    assert any(verification.APP_NAME in problem and "hardened runtime" in problem for problem in problems)


def test_an_app_missing_a_required_entitlement_is_refused(tmp_path: Path) -> None:
    folder = _write_release(tmp_path, _runtime_files())
    runner = FakeRunner()
    runner.app_entitlements = {"com.apple.security.device.audio-input": True}

    problems = _run(folder, runner)

    assert any("apple-events" in problem and "entitlement" in problem for problem in problems)


def test_an_app_entitlement_that_is_disabled_is_refused(tmp_path: Path) -> None:
    folder = _write_release(tmp_path, _runtime_files())
    runner = FakeRunner()
    runner.app_entitlements = {**APP_ENTITLEMENTS, "com.apple.security.device.audio-input": False}

    problems = _run(folder, runner)

    assert any("audio-input" in problem and "entitlement" in problem for problem in problems)


def test_an_app_without_entitlements_is_refused(tmp_path: Path) -> None:
    folder = _write_release(tmp_path, _runtime_files())
    runner = FakeRunner()
    runner.app_entitlements = ""

    problems = _run(folder, runner)

    assert any(verification.APP_NAME in problem and "no entitlements" in problem for problem in problems)


def test_an_app_with_malformed_entitlements_is_refused(tmp_path: Path) -> None:
    folder = _write_release(tmp_path, _runtime_files())
    runner = FakeRunner()
    runner.app_entitlements = "<plist><dict><key>broken"

    problems = _run(folder, runner)

    assert any(verification.APP_NAME in problem and "entitlements are invalid" in problem for problem in problems)


def test_an_app_with_entitlements_that_are_not_a_dictionary_is_refused(tmp_path: Path) -> None:
    folder = _write_release(tmp_path, _runtime_files())
    runner = FakeRunner()
    runner.app_entitlements = ["not", "a", "dictionary"]

    problems = _run(folder, runner)

    assert any(verification.APP_NAME in problem and "not a dictionary" in problem for problem in problems)


def test_a_refused_entitlements_command_is_refused(tmp_path: Path) -> None:
    folder = _write_release(tmp_path, _runtime_files())
    runner = FakeRunner()
    runner.entitlements_returncode = 1

    problems = _run(folder, runner)

    assert any("entitlements could not be read" in problem and "codesign" in problem for problem in problems)


def test_the_runtime_interpreter_without_the_hardened_runtime_is_refused(tmp_path: Path) -> None:
    folder = _write_release(tmp_path, _runtime_files())
    runner = FakeRunner()
    runner.interpreter_flags = "0x0"

    problems = _run(folder, runner)

    assert any("python3.12" in problem and "hardened runtime" in problem for problem in problems)


def test_the_runtime_interpreter_missing_a_required_entitlement_is_refused(tmp_path: Path) -> None:
    folder = _write_release(tmp_path, _runtime_files())
    runner = FakeRunner()
    runner.interpreter_entitlements = {key: value for key, value in RUNTIME_ENTITLEMENTS.items()
                                       if key != "com.apple.security.cs.allow-jit"}

    problems = _run(folder, runner)

    assert any("python3.12" in problem and "allow-jit" in problem for problem in problems)


def test_the_runtime_interpreter_with_invalid_entitlements_is_refused(tmp_path: Path) -> None:
    folder = _write_release(tmp_path, _runtime_files())
    runner = FakeRunner()
    runner.interpreter_entitlements = "not a plist"

    problems = _run(folder, runner)

    assert any("python3.12" in problem and "entitlements are invalid" in problem for problem in problems)


def test_a_runtime_library_without_the_hardened_runtime_is_not_required(tmp_path: Path) -> None:
    folder = _write_release(tmp_path, _runtime_files())
    runner = FakeRunner()
    runner.library_flags = "0x0"

    problems = _run(folder, runner)

    assert problems == []


def test_a_runtime_archive_without_a_main_interpreter_is_refused(tmp_path: Path) -> None:
    folder = _write_release(tmp_path, {"lib/libpython.dylib": MACHO})
    runner = FakeRunner()

    problems = _run(folder, runner)

    assert any("main interpreter" in problem for problem in problems)


def test_the_hardened_runtime_flag_requires_runtime_even_with_adhoc() -> None:
    assert entitlement_checks.hardened_runtime_problems("app", "flags=0x10002(adhoc,runtime)") == []
    assert entitlement_checks.hardened_runtime_problems("app", "flags=0x2(adhoc)") != []


def test_an_unsigned_local_release_skips_the_entitlement_checks(tmp_path: Path) -> None:
    folder = _write_release(tmp_path, _runtime_files())
    runner = FakeRunner()

    code = verification.main(["--folder", str(folder), "--release", RELEASE],
                             runner=runner, environment={})

    assert code == 0 and runner.commands == []
