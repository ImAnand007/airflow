import subprocess
from pathlib import Path

import pytest
import yaml

from tools.packaging.notarization import signed_image_commands

ROOT = Path(__file__).resolve().parents[2]
ACTION = ROOT / ".github/actions/signing/action.yml"
WORKFLOW = ROOT / ".github/workflows/release.yml"


def _action_steps() -> list[dict[str, object]]:
    return yaml.safe_load(ACTION.read_text(encoding="utf-8"))["runs"]["steps"]


def _step_script(steps: list[dict[str, object]], name: str) -> str:
    step = next(step for step in steps if step.get("name") == name)
    return str(step["run"])


def _workflow_jobs() -> dict[str, dict[str, object]]:
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]


def _write_fake_tools(directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    tools = {
        "base64": "cat > /dev/null\nprintf 'decoded'",
        "security": (
            'printf "security %s\\n" "$*" >> "$FAKE_LOG"\n'
            'if [ "${FAIL_COMMAND:-}" = "$1" ]; then exit 1; fi\n'
            'if [ "$1" = "find-identity" ]; then\n'
            '  printf \'  1) ABC "Developer ID Application: Example (TEAM)"\\n\'\n'
            "fi"
        ),
        "uuidgen": "echo fake-password",
        "xcrun": (
            'printf "xcrun %s\\n" "$*" >> "$FAKE_LOG"\n'
            'if [ "${FAIL_COMMAND:-}" = "$1" ]; then exit 1; fi'
        ),
    }
    for name, body in tools.items():
        path = directory / name
        path.write_text("#!/bin/sh\n" + body + "\n", encoding="utf-8")
        path.chmod(0o755)


def _fake_environment(tmp_path: Path, **extra: str) -> dict[str, str]:
    runner_temp = tmp_path / "runner"
    runner_temp.mkdir()
    tools = tmp_path / "bin"
    _write_fake_tools(tools)
    environment = {
        "PATH": f"{tools}:/usr/bin:/bin",
        "RUNNER_TEMP": str(runner_temp),
        "GITHUB_ENV": str(tmp_path / "github_env"),
        "FAKE_LOG": str(tmp_path / "calls.log"),
    }
    environment.update(extra)
    return environment


def _run_script(script: str, environment: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["/bin/bash", "--noprofile", "--norc", "-e", "-o", "pipefail", "-c", script],
        env=environment,
        text=True,
        capture_output=True,
        check=False,
    )


def _calls(tmp_path: Path) -> str:
    return (tmp_path / "calls.log").read_text(encoding="utf-8")


def test_the_signing_action_never_appends_the_temporary_keychain_to_user_keychains() -> None:
    script = _step_script(_action_steps(), "Import the certificate")

    assert "$(security list-keychains -d user" not in script
    assert "tr -d" not in script
    assert "login.keychain" not in script and "default-keychain" not in script
    assert 'security list-keychains -d user -s "$keychain"' in script


def test_the_signing_action_stores_the_notary_profile_in_the_temporary_keychain() -> None:
    script = _step_script(_action_steps(), "Store the notary key")

    assert 'xcrun notarytool store-credentials freefall-release' in script
    assert '--keychain "$keychain"' in script
    assert "FREEFALL_KEYCHAIN" in script


def test_a_successful_certificate_import_removes_the_decoded_certificate(tmp_path: Path) -> None:
    environment = _fake_environment(
        tmp_path,
        CERTIFICATE="ZmFrZQ==",
        CERTIFICATE_PASSWORD="password",
    )
    script = _step_script(_action_steps(), "Import the certificate")

    result = _run_script(script, environment)

    assert result.returncode == 0
    runner_temp = Path(environment["RUNNER_TEMP"])
    assert not (runner_temp / "certificate.p12").exists()
    exported = Path(environment["GITHUB_ENV"]).read_text(encoding="utf-8")
    assert "FREEFALL_SIGN_IDENTITY=Developer ID Application: Example (TEAM)" in exported
    assert f"FREEFALL_KEYCHAIN={runner_temp / 'release.keychain-db'}" in exported


def test_a_failed_certificate_import_still_removes_the_decoded_certificate(tmp_path: Path) -> None:
    environment = _fake_environment(
        tmp_path,
        CERTIFICATE="ZmFrZQ==",
        CERTIFICATE_PASSWORD="password",
        FAIL_COMMAND="import",
    )
    script = _step_script(_action_steps(), "Import the certificate")

    result = _run_script(script, environment)

    assert result.returncode != 0
    assert not (Path(environment["RUNNER_TEMP"]) / "certificate.p12").exists()


def test_a_successful_notary_store_removes_the_decoded_key(tmp_path: Path) -> None:
    keychain = tmp_path / "runner" / "release.keychain-db"
    environment = _fake_environment(
        tmp_path,
        NOTARY_KEY="ZmFrZQ==",
        NOTARY_KEY_ID="KEYID",
        NOTARY_ISSUER="issuer",
        FREEFALL_KEYCHAIN=str(keychain),
    )
    script = _step_script(_action_steps(), "Store the notary key")

    result = _run_script(script, environment)

    assert result.returncode == 0
    assert not (Path(environment["RUNNER_TEMP"]) / "notary.p8").exists()
    assert f"--keychain {keychain}" in _calls(tmp_path)
    assert "FREEFALL_NOTARY_PROFILE=freefall-release" in Path(environment["GITHUB_ENV"]).read_text()


def test_a_failed_notary_store_still_removes_the_decoded_key(tmp_path: Path) -> None:
    keychain = tmp_path / "runner" / "release.keychain-db"
    environment = _fake_environment(
        tmp_path,
        NOTARY_KEY="ZmFrZQ==",
        NOTARY_KEY_ID="KEYID",
        NOTARY_ISSUER="issuer",
        FREEFALL_KEYCHAIN=str(keychain),
        FAIL_COMMAND="notarytool",
    )
    script = _step_script(_action_steps(), "Store the notary key")

    result = _run_script(script, environment)

    assert result.returncode != 0
    assert not (Path(environment["RUNNER_TEMP"]) / "notary.p8").exists()


@pytest.mark.parametrize("job", ["engine", "app"])
def test_each_signing_job_cleans_the_temporary_keychain_after_any_outcome(job: str) -> None:
    cleanup = _workflow_jobs()[job]["steps"][-1]
    script = str(cleanup["run"])

    assert cleanup["if"] == "always()"
    assert 'security delete-keychain "$keychain"' in script
    assert "$RUNNER_TEMP/certificate.p12" in script
    assert "$RUNNER_TEMP/notary.p8" in script


@pytest.mark.parametrize("fail_command", ["", "delete-keychain"])
def test_the_release_cleanup_removes_the_keychain_and_secret_files(tmp_path: Path, fail_command: str) -> None:
    environment = _fake_environment(tmp_path, FAIL_COMMAND=fail_command)
    runner_temp = Path(environment["RUNNER_TEMP"])
    keychain = runner_temp / "release.keychain-db"
    keychain.write_text("keychain", encoding="utf-8")
    for name in ("certificate.p12", "notary.p8"):
        (runner_temp / name).write_text("secret", encoding="utf-8")
    script = str(_workflow_jobs()["app"]["steps"][-1]["run"])

    result = _run_script(script, environment)

    assert result.returncode == 0
    assert not keychain.exists()
    assert not (runner_temp / "certificate.p12").exists()
    assert not (runner_temp / "notary.p8").exists()
    assert f"security delete-keychain {keychain}" in _calls(tmp_path)


def test_local_notarization_without_a_keychain_keeps_its_commands_unchanged(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FREEFALL_KEYCHAIN", raising=False)
    build = ["dmgbuild", "settings.py", "Freefall.dmg"]

    commands = signed_image_commands(build, ("identity", "profile"), ("Freefall.app", "Freefall.zip"))

    assert commands == [
        ["/usr/bin/ditto", "-c", "-k", "--keepParent", "Freefall.app", "Freefall.zip"],
        ["/usr/bin/xcrun", "notarytool", "submit", "Freefall.zip", "--keychain-profile", "profile", "--wait"],
        ["/usr/bin/xcrun", "stapler", "staple", "Freefall.app"],
        ["/usr/bin/xcrun", "stapler", "validate", "Freefall.app"],
        build,
        ["/usr/bin/codesign", "--force", "--timestamp", "--sign", "identity", "Freefall.dmg"],
        ["/usr/bin/codesign", "--verify", "--strict", "Freefall.dmg"],
        ["/usr/bin/xcrun", "notarytool", "submit", "Freefall.dmg", "--keychain-profile", "profile", "--wait"],
        ["/usr/bin/xcrun", "stapler", "staple", "Freefall.dmg"],
    ]


def test_notarization_uses_the_temporary_keychain_when_set(monkeypatch: pytest.MonkeyPatch) -> None:
    keychain = "/runner/release.keychain-db"
    monkeypatch.setenv("FREEFALL_KEYCHAIN", keychain)
    build = ["dmgbuild", "settings.py", "Freefall.dmg"]

    commands = signed_image_commands(build, ("identity", "profile"), ("Freefall.app", "Freefall.zip"))

    submits = [command for command in commands if command[1:3] == ["notarytool", "submit"]]
    assert len(submits) == 2
    for submit in submits:
        assert submit[submit.index("--keychain-profile") + 1] == "profile"
        assert submit[submit.index("--keychain") + 1] == keychain
        assert submit[-1] == "--wait"

    signing = next(command for command in commands if command[0] == "/usr/bin/codesign" and "--sign" in command)
    assert signing[signing.index("--keychain") + 1] == keychain


def test_an_empty_keychain_variable_keeps_local_commands(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FREEFALL_KEYCHAIN", "")
    build = ["dmgbuild", "settings.py", "Freefall.dmg"]

    commands = signed_image_commands(build, ("identity", "profile"), ("Freefall.app", "Freefall.zip"))

    assert all(argument != "--keychain" for command in commands for argument in command)
