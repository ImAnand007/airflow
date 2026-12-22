from __future__ import annotations

from pathlib import Path

import pytest

from runtime.world import store
from tests.world.test_store import WORLD


@pytest.fixture
def path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    file = tmp_path / "world.yaml"
    monkeypatch.setenv("FREEFALL_WORLD_FILE", str(file))
    return file


def test_a_second_damaged_file_does_not_replace_the_first_one_kept_aside(path: Path) -> None:
    damages = [b"skills: [first", b"skills: [second", b"skills: [third"]

    for content in damages:
        path.write_bytes(content)
        store.save(WORLD)

    kept = [path.with_name(name).read_bytes() for name in ("world.yaml.bad", "world.yaml.bad.2", "world.yaml.bad.3")]
    assert kept == damages


def test_the_same_damaged_file_is_kept_aside_once(path: Path) -> None:
    for content in (b"skills: [first", b"skills: [second", b"skills: [first"):
        path.write_bytes(content)
        store.save(WORLD)

    assert sorted(file.name for file in path.parent.iterdir()) == ["world.yaml", "world.yaml.bad", "world.yaml.bad.2"]


def test_what_is_in_the_place_of_a_copy_and_cannot_be_read_is_left_alone(path: Path) -> None:
    mine = path.with_name("mine.txt")
    mine.write_text("mine", encoding="utf-8")
    path.with_name("world.yaml.bad").symlink_to(mine)
    path.write_bytes(b"oops: [")

    store.save(WORLD)

    assert mine.read_text(encoding="utf-8") == "mine"
    assert path.with_name("world.yaml.bad.2").read_bytes() == b"oops: ["


def test_clearing_removes_every_file_kept_aside_and_no_other(path: Path) -> None:
    mine = [path.with_name(name) for name in ("world.yaml.bad.txt", "world.yaml.backup", "old.world.yaml.bad")]
    for file in (*mine, path.with_name("world.yaml.bad"), path.with_name("world.yaml.bad.3")):
        file.write_text("oops: [", encoding="utf-8")
    store.save(WORLD)

    store.clear()

    assert sorted(path.parent.iterdir()) == sorted(mine)
