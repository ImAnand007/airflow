import json
import ntpath
import os
import shutil
import sys
import tempfile
from pathlib import Path

import pytest

from runtime.recall import store, transaction
from runtime.recall.schema import Fact, fact_for, global_scope

GLOBAL = global_scope()


def make_directory_link(link: Path, target: Path) -> None:
    try:
        link.symlink_to(target, target_is_directory=True)
    except OSError as error:
        pytest.skip(f"symbolic links are not permitted: {error}")


def assert_every_recall_entry_refuses(path: str) -> None:
    with pytest.raises(OSError):
        store.load(path)
    with pytest.raises(OSError):
        store.save([fact_for(GLOBAL, "note", "hello")], path)
    with pytest.raises(OSError):
        transaction.remember(fact_for(GLOBAL, "note", "hello"), path)
    with pytest.raises(OSError):
        transaction.forget(GLOBAL, "note", path)
    with pytest.raises(OSError):
        transaction.clear(path=path)


@pytest.mark.skipif(not hasattr(os, "symlink"), reason="directory links need symlinks")
def test_every_recall_entry_refuses_an_ancestor_symlink_redirect(tmp_path):
    outside = tmp_path / "outside"
    nested = outside / "nested"
    nested.mkdir(parents=True)
    linked = tmp_path / "linked"
    make_directory_link(linked, outside)
    target = str(linked / "nested" / "recall.json")

    assert_every_recall_entry_refuses(target)

    assert list(nested.iterdir()) == []


@pytest.mark.skipif(not hasattr(os, "symlink"), reason="directory links need symlinks")
def test_every_recall_entry_refuses_a_link_parent_traversal(tmp_path):
    one = tmp_path / "one"
    two = one / "two"
    victim_folder = one / "victim"
    two.mkdir(parents=True)
    victim_folder.mkdir()
    victim = victim_folder / "recall.json"
    victim.write_text(json.dumps({"version": store.VERSION, "facts": []}), encoding="utf-8")
    os.chmod(victim, 0o600)
    jump = tmp_path / "jump"
    make_directory_link(jump, two)
    target = os.path.join(str(tmp_path), "jump", "..", "victim", "recall.json")

    assert_every_recall_entry_refuses(target)

    assert json.loads(victim.read_text(encoding="utf-8")) == {"version": store.VERSION, "facts": []}
    assert not (tmp_path / "victim").exists()
    assert list(victim_folder.iterdir()) == [victim]


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS system symlinks live under /var")
def test_a_macos_system_symlink_temp_prefix_is_allowed():
    folder = tempfile.mkdtemp(prefix="freefall-recall-")
    try:
        path = os.path.join(folder, "recall.json")
        transaction.remember(fact_for(GLOBAL, "note", "hello"), path)

        assert store.load(path) == [Fact(GLOBAL, "note", "hello")]
    finally:
        shutil.rmtree(folder, ignore_errors=True)


@pytest.mark.skipif(os.name != "posix", reason="directory permissions are a POSIX idea")
def test_a_failed_unlink_still_unlocks_and_closes_the_lock_handle(tmp_path):
    path = str(tmp_path / "recall.json")
    transaction.remember(fact_for(GLOBAL, "note", "first"), path)
    lock = tmp_path / "recall.json.lock"
    lock.write_text("", encoding="utf-8")
    os.chmod(lock, 0o600)
    os.chmod(tmp_path, 0o500)
    try:
        with pytest.raises(OSError):
            transaction.remember(fact_for(GLOBAL, "note", "second"), path)
    finally:
        os.chmod(tmp_path, 0o700)

    transaction.remember(fact_for(GLOBAL, "note", "third"), path)

    assert store.load(path) == [Fact(GLOBAL, "note", "third")]
    assert not lock.exists()


@pytest.mark.parametrize(
    "path",
    [
        r"C:..\recall.json",
        r"C:..",
        r"C:..\..\recall.json",
        r"C:recall.json",
        r"C:\Users\..\recall.json",
        r"C:/Users/../recall.json",
    ],
)
def test_windows_drive_relative_and_parent_paths_are_refused(path):
    assert not store.is_safe_target_path(path, ntpath)


@pytest.mark.parametrize(
    "path",
    [
        r"C:\Users\example\recall.json",
        r"C:/Users/example/recall.json",
        r"\\server\share\recall.json",
    ],
)
def test_windows_absolute_paths_without_parent_segments_are_safe(path):
    assert store.is_safe_target_path(path, ntpath)


@pytest.mark.skipif(os.name != "nt", reason="Windows keeps a stable lock file")
def test_windows_releases_and_keeps_the_stable_lock_file(tmp_path):
    path = str(tmp_path / "recall.json")
    lock = tmp_path / "recall.json.lock"

    transaction.remember(fact_for(GLOBAL, "note", "hello"), path)
    assert transaction.forget(GLOBAL, "note", path) is True
    assert lock.exists()

    transaction.remember(fact_for(GLOBAL, "note", "again"), path)
    assert store.load(path) == [Fact(GLOBAL, "note", "again")]
