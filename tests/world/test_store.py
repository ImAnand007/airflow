from __future__ import annotations

import os
import stat
import subprocess
import sys
import threading
from dataclasses import replace
from pathlib import Path

import pytest

from runtime.actions import parse_line
from runtime.historyclear import clear_learnt
from runtime.recall import access
from runtime.world import store
from runtime.world.limits import MAX_FILE_BYTES
from runtime.world.schema import App, Request, Skill, World

REPOSITORY = Path(__file__).resolve().parents[2]
WORLD = World(
    {"com.apple.finder": App("com.apple.finder", "Finder", {"key cmd+shift+n": ('textfield "Name"',)})},
    {"create folder": Skill("create folder", "com.apple.finder",
                            (replace(parse_line('type textfield "Name" "{name}"'), raw=""),), ("name",),
                            "crea una carpeta: rápido", ('row "{name}"',), wins=3)},
    (Request("creá una carpeta que se llame {name}", "es",
             (replace(parse_line('run "create folder" "{name}"'), raw=""),), wins=2),),
)
CLEAR_HISTORY = """
from runtime import me
from runtime.historyclear import handle_history_clear
from runtime.live import LiveCommand
from tests.support.live_fakes import FakeExecutor, FakeRouter, FakeSession

live = LiveCommand(FakeSession(), FakeExecutor(), router=FakeRouter({}), log=lambda *_: None,
                   vault_factory=lambda: me.Vault({}))
handle_history_clear(live, lambda record: print(record.entries))
handle_history_clear(object(), lambda record: print(record.entries))
live.close()
"""


@pytest.fixture
def path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    file = tmp_path / "world.yaml"
    monkeypatch.setenv("FREEFALL_WORLD_FILE", str(file))
    return file


def noted(world: World, bundle: str) -> World:
    return replace(world, apps={**world.apps, bundle: App(bundle, bundle)})


def test_a_missing_file_is_an_empty_world_and_is_not_created(path: Path) -> None:
    assert store.load() == World()
    assert store.clear() == 0
    assert not path.exists()


def test_a_world_survives_a_save_and_a_load(path: Path) -> None:
    store.save(WORLD)

    assert store.load() == WORLD
    assert store.load(str(path)) == WORLD
    assert [file.name for file in path.parent.iterdir()] == ["world.yaml"]


def test_the_file_reads_as_action_lines_a_person_can_edit(path: Path) -> None:
    store.save(WORLD)

    text = path.read_text(encoding="utf-8")
    assert '    - type textfield "Name" "{name}"\n' in text
    assert "rápido" in text and "!!" not in text

    path.write_text(text.replace("create folder", "new folder"), encoding="utf-8")
    assert list(store.load().skills) == ["new folder"]
    assert store.load().requests[0].lines[0].text == "new folder"


@pytest.mark.skipif(os.name != "posix", reason="file modes are a POSIX idea")
def test_the_file_is_owner_only(path: Path) -> None:
    store.save(WORLD)

    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_update_returns_the_world_as_it_was_stored(path: Path) -> None:
    store.save(WORLD)
    unreachable = replace(WORLD, requests=(replace(WORLD.requests[0], ask="no value here"),))

    stored = store.update(lambda _: unreachable)

    assert stored.requests == ()
    assert store.load() == stored


def test_an_update_that_changes_nothing_leaves_the_file_as_the_person_wrote_it(path: Path) -> None:
    path.write_text("# mine\nskills:\n", encoding="utf-8")

    store.update(lambda world: world)

    assert path.read_text(encoding="utf-8") == "# mine\nskills:\n"


def test_updates_from_several_threads_are_all_kept(path: Path) -> None:
    names = [f"app.{number}" for number in range(8)]
    workers = [threading.Thread(target=store.update, args=(lambda world, name=name: noted(world, name),))
               for name in names]

    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join()

    assert set(store.load().apps) == set(names)


@pytest.mark.parametrize("content", [b"skills: [unclosed", b"\xff\xfe\x00broken", b"version: 9", b"- a list"])
def test_a_corrupt_file_is_an_empty_world_and_is_kept_aside_before_the_next_write(path: Path, content: bytes) -> None:
    path.write_bytes(content)

    assert store.load() == World()
    assert path.read_bytes() == content

    store.save(WORLD)
    assert store.load() == WORLD
    assert path.with_name("world.yaml.bad").read_bytes() == content


def test_a_file_with_one_unreadable_skill_is_kept_aside_before_that_skill_is_lost(path: Path) -> None:
    store.save(WORLD)
    edited = path.read_text(encoding="utf-8").replace("skills:\n", "skills:\n  mine:\n    app: x\n    steps: [oops]\n")
    path.write_text(edited, encoding="utf-8")

    store.update(lambda world: noted(world, "com.apple.mail"))

    assert set(store.load().skills) == {"create folder"}
    assert path.with_name("world.yaml.bad").read_text(encoding="utf-8") == edited


@pytest.mark.skipif(os.name != "posix", reason="a limit on the size of a file is a POSIX idea")
@pytest.mark.parametrize("pasted", [
    "skills:\n  pasted:\n    app: com.apple.finder\n    steps: [key cmd+n]\n",
    "taken: [one]\ntaken: [two]\n",
])
def test_a_file_that_names_an_entry_twice_is_kept_aside_before_the_first_one_is_lost(path: Path, pasted: str) -> None:
    store.save(replace(WORLD, requests=()))
    edited = path.read_text(encoding="utf-8") + pasted
    path.write_text(edited, encoding="utf-8")

    store.update(lambda world: noted(world, "app.new"))

    assert path.with_name("world.yaml.bad").read_text(encoding="utf-8") == edited


def test_a_corrupt_file_stays_where_it_is_when_the_new_one_cannot_be_written(path: Path) -> None:
    import resource
    path.write_bytes(b"oops: [")
    limits = resource.getrlimit(resource.RLIMIT_FSIZE)

    resource.setrlimit(resource.RLIMIT_FSIZE, (100, limits[1]))
    try:
        with pytest.raises(OSError):
            store.save(WORLD)
    finally:
        resource.setrlimit(resource.RLIMIT_FSIZE, limits)

    assert path.read_bytes() == b"oops: ["


def test_the_load_after_an_update_does_not_read_the_file_again(path: Path) -> None:
    stored = store.update(lambda _: WORLD)

    assert store.load() is stored


def test_a_link_is_an_empty_world_and_its_target_is_never_changed(path: Path) -> None:
    store.save(WORLD)
    real = path.rename(path.with_name("real.yaml"))
    content = real.read_bytes()
    path.symlink_to(real)

    assert store.load() == World()
    for refused in (store.clear, lambda: store.save(World())):
        with pytest.raises(OSError):
            refused()
    assert real.read_bytes() == content


def test_a_file_that_is_too_large_is_an_empty_world_that_can_only_be_cleared(path: Path) -> None:
    path.write_bytes(b"#" * (MAX_FILE_BYTES + 1))

    assert store.load() == World()
    with pytest.raises(OSError):
        store.save(WORLD)
    assert store.clear() == 0
    assert not path.exists()


def test_clearing_counts_what_was_learned_and_removes_the_file_kept_aside(path: Path) -> None:
    path.write_text("oops: [", encoding="utf-8")
    store.save(WORLD)

    assert store.clear() == 3
    assert list(path.parent.iterdir()) == []
    assert store.load() == World()


def test_clearing_also_removes_what_was_being_learned(path: Path) -> None:
    is_learning, may_end = threading.Event(), threading.Event()

    def learned(_: World) -> World:
        is_learning.set()
        may_end.wait(5)
        return WORLD

    learning, clearing = threading.Thread(target=store.update, args=(learned,)), threading.Thread(target=store.clear)
    learning.start()
    is_learning.wait(5)
    clearing.start()
    clearing.join(0.1)
    may_end.set()
    learning.join()
    clearing.join()

    assert not path.exists()


def test_an_untrusted_caller_cannot_read_or_change_the_world(path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FREEFALL_WORLD", "1")
    store.save(WORLD)

    with access.untrusted():
        assert not store.is_enabled()
        for refused in (store.load, store.clear, lambda: store.save(World())):
            with pytest.raises(PermissionError):
                refused()

    assert store.load() == WORLD


def test_the_environment_decides_over_the_shipped_setting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FREEFALL_WORLD", raising=False)
    monkeypatch.delenv("CHE_WORLD", raising=False)
    assert store.is_enabled()

    monkeypatch.setenv("FREEFALL_WORLD", "0")
    assert not store.is_enabled()


def test_clearing_what_was_learnt_counts_the_decisions_and_the_world(path: Path, tmp_path: Path) -> None:
    logs = tmp_path / "logs"
    logs.mkdir()
    (logs / "decisions.jsonl").write_text("{}\n{}\n", encoding="utf-8")
    store.save(WORLD)

    assert clear_learnt(str(logs)) == 2 + 3
    assert not path.exists()


def test_clearing_the_history_clears_the_world(path: Path, tmp_path: Path) -> None:
    store.save(WORLD)
    environment = {**os.environ, "HOME": str(tmp_path), "FREEFALL_LOGS": str(tmp_path / "logs"),
                   "FREEFALL_PLANS": str(tmp_path / "plans.json"), "FREEFALL_WORLD_FILE": str(path)}

    completed = subprocess.run([sys.executable, "-c", CLEAR_HISTORY], cwd=REPOSITORY, env=environment,
                               capture_output=True, text=True, timeout=60, check=True)

    assert completed.stdout.split() == ["3", "0"]
    assert not path.exists()
