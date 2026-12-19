from __future__ import annotations

import os
import plistlib
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from tools.packaging import build_offline


class ConcurrentCreator:
    def __init__(self, contents: bytes) -> None:
        self.contents = contents

    def link(self, source: Path, target: Path) -> None:
        target.write_bytes(self.contents)
        os.link(source, target)


@dataclass
class FakeBuild:
    calls: list[list[str]] = field(default_factory=list)
    dmg_contents: bytes = b"new image"

    def run(self, command: list[str], *, check: bool, cwd: str) -> subprocess.CompletedProcess[str]:
        self.calls.append(list(command))
        if "dmgbuild" in command:
            Path(command[-1]).write_bytes(self.dmg_contents)

        return subprocess.CompletedProcess(command, 0)

    def validate(self, source: Path, release: str) -> None:
        pass

    def stage(self, source: Path, destination: Path, release: str) -> None:
        destination.mkdir(parents=True)
        (destination / "manifest.json").write_text("{}", encoding="utf-8")

    def draw_background(self, path: str) -> str:
        Path(path).write_bytes(b"png")
        return path


def make_app_bundle(root: Path) -> Path:
    bundle = root / "production" / "Freefall.app"
    contents = bundle / "Contents"
    (contents / "Resources").mkdir(parents=True)
    with (contents / "Info.plist").open("wb") as file:
        plistlib.dump({"CFBundleIdentifier": "app.freefall.mac"}, file)

    return bundle


def make_request(tmp_path: Path) -> build_offline.OfflineRequest:
    payload = tmp_path / "payload"
    payload.mkdir()
    (payload / "manifest.json").write_text("{}", encoding="utf-8")

    return build_offline.OfflineRequest(payload, "1.2.3", tmp_path / "dist")


def make_dependencies(
    tmp_path: Path, link: build_offline.Linker
) -> tuple[FakeBuild, build_offline.OfflineDependencies]:
    fake = FakeBuild()
    dependencies = build_offline.OfflineDependencies(
        run=fake.run,
        validate=fake.validate,
        stage=fake.stage,
        app_bundle=make_app_bundle(tmp_path),
        draw_background=fake.draw_background,
        link=link,
    )
    return fake, dependencies


def test_publish_image_links_the_image_and_removes_the_staged_file(tmp_path: Path) -> None:
    staging = tmp_path / "staging"
    staging.mkdir()
    staged = staging / "image.dmg"
    staged.write_bytes(b"private image")
    staged.chmod(0o600)
    target = tmp_path / "image.dmg"

    build_offline.publish_image(staged, target, os.link)

    assert target.read_bytes() == b"private image"
    assert not staged.exists() and list(staging.iterdir()) == []
    if sys.platform != "win32":
        assert target.stat().st_mode & 0o777 == 0o600


def test_a_concurrent_destination_created_before_link_is_never_overwritten(tmp_path: Path) -> None:
    staged = tmp_path / "image.dmg"
    staged.write_bytes(b"new image")
    target = tmp_path / "published.dmg"
    creator = ConcurrentCreator(b"concurrent image")

    with pytest.raises(FileExistsError, match="refusing to overwrite"):
        build_offline.publish_image(staged, target, creator.link)

    assert target.read_bytes() == b"concurrent image"
    assert not staged.exists()


def test_a_concurrent_destination_created_during_build_is_refused_without_leftovers(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    request = make_request(tmp_path)
    target = request.out / build_offline.offline_dmg_name(request.release)
    fake, dependencies = make_dependencies(tmp_path, ConcurrentCreator(b"concurrent image").link)

    code = build_offline.main(
        ["--payload", str(request.payload), "--release", request.release, "--out", str(request.out)],
        dependencies=dependencies,
    )

    assert code == 1 and "refusing to overwrite" in capsys.readouterr().err
    assert target.read_bytes() == b"concurrent image"
    assert list(request.out.iterdir()) == [target]
    assert any("dmgbuild" in command for command in fake.calls)
