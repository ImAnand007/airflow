from __future__ import annotations

import plistlib
import shlex
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from tools.packaging import build_dmg, build_offline
from tools.packaging.release import release_version


@dataclass
class FakeBuild:
    calls: list[list[str]] = field(default_factory=list)
    validations: list[tuple[Path, str]] = field(default_factory=list)
    staged: list[tuple[Path, Path, str]] = field(default_factory=list)
    observed_plist: dict[str, object] | None = None
    observed_payload_files: list[str] = field(default_factory=list)
    observed_settings: str = ""
    observed_background: bool = False
    reject_validation: bool = False
    reject_stage: bool = False
    fail_on: str = ""
    dmg_contents: bytes = b"offline image"

    def run(self, command: list[str], *, check: bool, cwd: str) -> subprocess.CompletedProcess[str]:
        self.calls.append(list(command))
        if self.fail_on and self.fail_on in " ".join(command):
            raise OSError("command failed")

        if "dmgbuild" in command:
            settings = Path(command[command.index("-s") + 1])
            self.observed_settings = settings.read_text(encoding="utf-8")
            self.observed_background = (settings.parent / "background.png").is_file()
            Path(command[-1]).write_bytes(self.dmg_contents)
        elif "--verify" in command:
            self.observe_app(Path(command[-1]))

        return subprocess.CompletedProcess(command, 0)

    def observe_app(self, app: Path) -> None:
        with (app / "Contents" / "Info.plist").open("rb") as file:
            self.observed_plist = plistlib.load(file)

        payload = app / "Contents" / "Resources" / "Payload"
        self.observed_payload_files = sorted(
            str(path.relative_to(payload)) for path in payload.rglob("*") if path.is_file()
        )

    def validate(self, source: Path, release: str) -> None:
        self.validations.append((source, release))
        if self.reject_validation:
            raise ValueError("invalid payload")

    def stage(self, source: Path, destination: Path, release: str) -> None:
        if destination.exists():
            raise AssertionError("the payload destination must not exist")
        self.staged.append((source, destination, release))
        if self.reject_stage:
            raise ValueError("bad payload")

        destination.mkdir(parents=True)
        (destination / "manifest.json").write_text("{}", encoding="utf-8")
        (destination / "runtime.tar.xz").write_bytes(b"payload")

    def draw_background(self, path: str) -> str:
        Path(path).write_bytes(b"png")
        return path

    def dependencies(self, app_bundle: Path) -> build_offline.OfflineDependencies:
        return build_offline.OfflineDependencies(run=self.run, validate=self.validate, stage=self.stage,
                                                 app_bundle=app_bundle, draw_background=self.draw_background)


def make_payload(root: Path) -> Path:
    payload = root / "payload"
    payload.mkdir()
    (payload / "manifest.json").write_text("{}", encoding="utf-8")
    return payload


def make_app_bundle(root: Path) -> Path:
    bundle = root / "production" / "Freefall.app"
    contents = bundle / "Contents"
    (contents / "Resources").mkdir(parents=True)
    info = {
        "CFBundleName": "Freefall",
        "CFBundleIdentifier": "app.freefall.mac",
        "CFBundleShortVersionString": "0.0.1",
        "FreefallSetupURL": "https://example.invalid/manifest.json",
        "KeepMe": True,
    }
    with (contents / "Info.plist").open("wb") as file:
        plistlib.dump(info, file)
    return bundle


def test_dry_run_validates_payload_prints_local_commands_and_writes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = FakeBuild()
    payload = make_payload(tmp_path)
    out = tmp_path / "dist"

    code = build_offline.main(
        ["--payload", str(payload), "--release", "1.2.3", "--out", str(out), "--dry-run"],
        dependencies=fake.dependencies(tmp_path / "unused.app"),
    )

    output = capsys.readouterr().out
    commands = [shlex.split(line) for line in output.splitlines()]
    assert code == 0 and len(commands) == 4
    assert fake.validations == [(payload, "1.2.3")]
    assert fake.calls == [] and fake.staged == []
    assert commands[0] == build_dmg.app_build_command()
    assert commands[1][:-1] == build_dmg.local_signing_command()[:-1]
    assert commands[2][:-1] == build_dmg.verifying_command()[:-1]
    assert commands[1][-1] == commands[2][-1] and commands[1][-1] != build_dmg.APP_BUNDLE
    assert commands[-1][1:4] == ["-m", "dmgbuild", "-s"]
    assert commands[-1][-1] == str(out / "Freefall-1.2.3-offline.dmg")
    for forbidden in ("notarytool", "stapler", "--options", "--timestamp"):
        assert forbidden not in output
    assert not out.exists()


def test_dry_run_defaults_to_the_project_release(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    fake = FakeBuild()
    payload = make_payload(tmp_path)

    code = build_offline.main(
        ["--payload", str(payload), "--out", str(tmp_path / "dist"), "--dry-run"],
        dependencies=fake.dependencies(tmp_path / "unused.app"),
    )

    assert code == 0
    assert f"Freefall-{release_version()}-offline.dmg" in capsys.readouterr().out


@pytest.mark.parametrize("release", ["", "1.2", "../1.2.3", "1.2.3-rc/../x", "1.2.3;rm", "1.2.3-rc 1"])
def test_an_unsafe_release_is_refused_before_payload_validation(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], release: str
) -> None:
    fake = FakeBuild()
    payload = make_payload(tmp_path)

    code = build_offline.main(
        ["--payload", str(payload), "--release", release, "--out", str(tmp_path / "dist"), "--dry-run"],
        dependencies=fake.dependencies(tmp_path / "unused.app"),
    )

    assert code == 1 and "release" in capsys.readouterr().err.lower()
    assert fake.validations == [] and fake.calls == [] and fake.staged == []


def test_dry_run_reports_a_payload_problem_and_prints_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = FakeBuild(reject_validation=True)
    payload = make_payload(tmp_path)

    code = build_offline.main(
        ["--payload", str(payload), "--release", "1.2.3", "--out", str(tmp_path / "dist"), "--dry-run"],
        dependencies=fake.dependencies(tmp_path / "unused.app"),
    )

    captured = capsys.readouterr()
    assert code == 1 and "invalid payload" in captured.err and captured.out == ""


def test_the_offline_plist_removes_the_setup_url_and_marks_the_bundled_payload(tmp_path: Path) -> None:
    contents = tmp_path / "Freefall.app" / "Contents"
    contents.mkdir(parents=True)
    plist = contents / "Info.plist"
    with plist.open("wb") as file:
        plistlib.dump({"CFBundleIdentifier": "app.freefall.mac",
                       "FreefallSetupURL": "https://example.invalid/manifest.json"}, file)

    build_offline.write_offline_info_plist(plist, "2.0.0")

    with plist.open("rb") as file:
        info = plistlib.load(file)
    assert "FreefallSetupURL" not in info
    assert info["FreefallBundledPayload"] is True
    assert info["CFBundleShortVersionString"] == "2.0.0"
    assert info["CFBundleVersion"] == "2.0.0"
    assert info["CFBundleIdentifier"] == "app.freefall.mac"
    assert (contents / "Resources" / "en.lproj" / "InfoPlist.strings").is_file()


def test_offline_build_signs_a_private_copy_and_publishes_only_the_image(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = FakeBuild()
    payload = make_payload(tmp_path)
    bundle = make_app_bundle(tmp_path)
    out = tmp_path / "dist"

    code = build_offline.main(
        ["--payload", str(payload), "--release", "1.2.3", "--out", str(out)],
        dependencies=fake.dependencies(bundle),
    )

    final = out / "Freefall-1.2.3-offline.dmg"
    assert code == 0 and final.read_bytes() == fake.dmg_contents
    assert list(out.iterdir()) == [final]
    assert fake.validations == [] and len(fake.calls) == 4
    assert fake.calls[0] == build_dmg.app_build_command()
    signing, verification = fake.calls[1], fake.calls[2]
    assert signing[:-1] == build_dmg.local_signing_command()[:-1]
    assert verification[:-1] == build_dmg.verifying_command()[:-1]
    assert signing[-1] == verification[-1] and signing[-1] != str(bundle)
    assert "dmgbuild" in fake.calls[3]
    assert "notarytool" not in " ".join(" ".join(command) for command in fake.calls)
    assert "stapler" not in " ".join(" ".join(command) for command in fake.calls)

    private_payload = Path(signing[-1]) / "Contents" / "Resources" / "Payload"
    assert fake.staged == [(payload, private_payload, "1.2.3")]
    assert fake.observed_payload_files == ["manifest.json", "runtime.tar.xz"]
    assert fake.observed_plist is not None
    assert "FreefallSetupURL" not in fake.observed_plist
    assert fake.observed_plist["FreefallBundledPayload"] is True
    assert fake.observed_plist["CFBundleShortVersionString"] == "1.2.3"
    assert str(Path(signing[-1])) in fake.observed_settings and fake.observed_background

    assert not (bundle / "Contents" / "Resources" / "Payload").exists()
    with (bundle / "Contents" / "Info.plist").open("rb") as file:
        original = plistlib.load(file)
    assert original["FreefallSetupURL"] == "https://example.invalid/manifest.json"
    assert "FreefallBundledPayload" not in original
    assert str(final) in capsys.readouterr().out


def test_an_existing_offline_image_is_never_overwritten(tmp_path: Path) -> None:
    fake = FakeBuild()
    payload = make_payload(tmp_path)
    out = tmp_path / "dist"
    out.mkdir()
    existing = out / "Freefall-1.2.3-offline.dmg"
    existing.write_bytes(b"old image")

    code = build_offline.main(
        ["--payload", str(payload), "--release", "1.2.3", "--out", str(out)],
        dependencies=fake.dependencies(make_app_bundle(tmp_path)),
    )

    assert code == 1 and existing.read_bytes() == b"old image"
    assert fake.calls == [] and fake.staged == [] and fake.validations == []


def test_a_payload_failure_leaves_the_normal_bundle_and_output_untouched(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = FakeBuild(reject_stage=True)
    payload = make_payload(tmp_path)
    bundle = make_app_bundle(tmp_path)
    out = tmp_path / "dist"

    code = build_offline.main(
        ["--payload", str(payload), "--release", "1.2.3", "--out", str(out)],
        dependencies=fake.dependencies(bundle),
    )

    assert code == 1 and "bad payload" in capsys.readouterr().err
    assert fake.calls == [build_dmg.app_build_command()]
    assert not out.exists() and not (bundle / "Contents" / "Resources" / "Payload").exists()


def test_a_failed_image_command_leaves_no_partial_output(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = FakeBuild(fail_on="dmgbuild")
    payload = make_payload(tmp_path)
    bundle = make_app_bundle(tmp_path)
    out = tmp_path / "dist"

    code = build_offline.main(
        ["--payload", str(payload), "--release", "1.2.3", "--out", str(out)],
        dependencies=fake.dependencies(bundle),
    )

    assert code == 1 and "command failed" in capsys.readouterr().err
    assert not (out / "Freefall-1.2.3-offline.dmg").exists()
    assert out.is_dir() and list(out.iterdir()) == []
