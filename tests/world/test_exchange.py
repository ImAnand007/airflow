from __future__ import annotations

import os
import stat
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import pytest

from runtime import me
from runtime.recall import access
from runtime.world import store
from runtime.world.__main__ import main
from runtime.world.exchange import read_shared, write_shared
from runtime.world.limits import MAX_FILE_BYTES
from runtime.world.schema import World
from tests.world.test_store import WORLD

SHARED = replace(WORLD, skills={"create folder": replace(WORLD.skills["create folder"], wins=0)},
                 requests=(replace(WORLD.requests[0], wins=0),))


@pytest.fixture
def folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    monkeypatch.setenv("FREEFALL_WORLD_FILE", str(tmp_path / "world.yaml"))
    monkeypatch.setenv("FREEFALL_ME", str(tmp_path / "me.yaml"))
    me.reload()
    store.save(WORLD)
    yield tmp_path
    me.reload()


def test_what_one_person_shares_is_known_by_another(folder: Path) -> None:
    file = str(folder / "shared.yaml")

    assert write_shared(file) == SHARED

    store.clear()
    assert read_shared(file) == SHARED
    assert store.load() == SHARED
    assert read_shared(file) == World()


def test_the_shared_file_reads_like_the_stored_one_and_is_owner_only(folder: Path) -> None:
    file = folder / "shared.yaml"

    write_shared(str(file), "Finder")

    text = file.read_text(encoding="utf-8")
    assert text.startswith("# ") and "wins" not in text and '    - type textfield "Name" "{name}"\n' in text
    assert os.name != "posix" or stat.S_IMODE(file.stat().st_mode) == 0o600


def test_what_the_person_wrote_about_themselves_does_not_leave(folder: Path) -> None:
    (folder / "me.yaml").write_text("name: Name\n", encoding="utf-8")
    me.reload()

    with pytest.raises(ValueError):
        write_shared(str(folder / "shared.yaml"))
    assert not (folder / "shared.yaml").exists()


def test_the_file_freefall_learns_in_is_never_written_over_or_read_as_shared(folder: Path) -> None:
    own = str(folder / "world.yaml")

    for refused in (write_shared, read_shared):
        with pytest.raises(ValueError):
            refused(own)
    assert store.load() == WORLD


@pytest.mark.parametrize("content", [
    b"", b"skills: [unclosed", b"\xff\xfe\x00broken", b"version: 9", b"- a list", b"[" * 5000,
    b"requests:\n- {ask: x, lang: en, lines: &a ['open_app \"X\"']}\n- {ask: y, lang: en, lines: *a}\n",
])
def test_a_file_that_shares_nothing_is_refused_and_changes_nothing(folder: Path, content: bytes) -> None:
    file = folder / "shared.yaml"
    file.write_bytes(content)

    with pytest.raises(ValueError):
        read_shared(str(file))
    assert store.load() == WORLD


def test_a_link_and_a_file_that_is_too_large_are_refused(folder: Path) -> None:
    real, link, large = folder / "real.yaml", folder / "link.yaml", folder / "large.yaml"
    write_shared(str(real))
    link.symlink_to(real)
    large.write_bytes(b"#" * (MAX_FILE_BYTES + 1))
    content = real.read_bytes()

    for refused in (lambda: read_shared(str(link)), lambda: write_shared(str(link)), lambda: read_shared(str(large))):
        with pytest.raises(OSError):
            refused()
    assert real.read_bytes() == content


def test_a_model_or_an_external_tool_cannot_share_or_take(folder: Path) -> None:
    file = str(folder / "shared.yaml")
    write_shared(file)

    with access.untrusted():
        for refused in (write_shared, read_shared):
            with pytest.raises(PermissionError):
                refused(file)


def test_the_command_line_exports_one_app_and_imports_it(folder: Path, capsys: pytest.CaptureFixture[str]) -> None:
    file = str(folder / "shared.yaml")

    assert main(["export", file, "--app", "finder"]) == 0
    assert capsys.readouterr().out == "com.apple.finder\tcreate folder\n1 skills, 1 requests, 1 app maps\n"

    store.clear()
    assert main(["import", file]) == 0
    assert main(["import", file]) == 0
    assert capsys.readouterr().out.endswith("0 skills, 0 requests, 0 app maps\n")
    assert store.load() == SHARED


@pytest.mark.parametrize("arguments", [["export", "shared.yaml", "--app", "Mail"], ["import", "missing.yaml"]])
def test_the_command_line_says_what_is_wrong(folder: Path, monkeypatch: pytest.MonkeyPatch, arguments: list[str],
                                             capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.chdir(folder)

    assert main(arguments) == 2
    assert capsys.readouterr().err.startswith("error: ")
    assert not (folder / "shared.yaml").exists()
