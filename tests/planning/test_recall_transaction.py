import json
import os
import stat
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from runtime.recall import store, transaction
from runtime.recall.__main__ import main
from runtime.recall.schema import Fact, app_scope, fact_for, global_scope

GLOBAL = global_scope()
MAIL = app_scope("com.apple.mail")


def test_remember_replaces_and_forget_reports_whether_it_dropped_a_fact(tmp_path):
    path = str(tmp_path / "recall.json")

    transaction.remember(fact_for(GLOBAL, "favorite drink", "flat white"), path)
    transaction.remember(fact_for(GLOBAL, "Favorite Drink", "tea"), path)

    assert store.load(path) == [Fact(GLOBAL, "favorite drink", "tea")]
    assert transaction.forget(GLOBAL, "favorite drink", path) is True
    assert transaction.forget(GLOBAL, "favorite drink", path) is False


def test_clear_drops_one_scope_or_every_fact(tmp_path):
    path = str(tmp_path / "recall.json")
    transaction.remember(fact_for(GLOBAL, "favorite drink", "flat white"), path)
    transaction.remember(fact_for(MAIL, "sign off", "Best, Sam"), path)

    assert transaction.clear(MAIL, path) is True
    assert store.load(path) == [Fact(GLOBAL, "favorite drink", "flat white")]
    assert transaction.clear(MAIL, path) is False

    assert transaction.clear(path=path) is True
    assert store.load(path) == []
    assert transaction.clear(path=path) is False


def test_the_command_line_uses_the_transaction_lock_and_leaves_no_lock_file(tmp_path, monkeypatch):
    path = tmp_path / "recall.json"
    monkeypatch.setenv("FREEFALL_RECALL", str(path))

    assert main(["update", "favorite drink", "flat white"]) == 0
    assert main(["forget", "favorite drink"]) == 0

    assert store.load(str(path)) == []
    assert [entry.name for entry in tmp_path.iterdir()] == ["recall.json"]


def test_a_linked_recall_file_fails_closed_for_every_mutation(tmp_path):
    real = tmp_path / "real.json"
    original = {"version": store.VERSION, "facts": []}
    real.write_text(json.dumps(original), encoding="utf-8")
    os.chmod(real, 0o600)
    link = tmp_path / "recall.json"
    link.symlink_to(real)

    with pytest.raises(OSError):
        transaction.remember(fact_for(GLOBAL, "note", "hello"), str(link))
    with pytest.raises(OSError):
        transaction.forget(GLOBAL, "note", str(link))
    with pytest.raises(OSError):
        transaction.clear(path=str(link))

    assert json.loads(real.read_text(encoding="utf-8")) == original


def test_a_linked_lock_file_fails_closed_without_writing(tmp_path):
    path = tmp_path / "recall.json"
    target = tmp_path / "target.txt"
    target.write_text("keep", encoding="utf-8")
    lock = tmp_path / "recall.json.lock"
    lock.symlink_to(target)

    with pytest.raises(OSError):
        transaction.remember(fact_for(GLOBAL, "note", "hello"), str(path))

    assert target.read_text(encoding="utf-8") == "keep"
    assert not path.exists()


def test_simultaneous_command_line_and_service_writers_keep_every_fact(tmp_path, monkeypatch):
    path = tmp_path / "recall.json"
    monkeypatch.setenv("FREEFALL_RECALL", str(path))
    workers = 8
    barrier = threading.Barrier(workers)

    def write(worker: int) -> None:
        barrier.wait()
        for step in range(5):
            key = f"worker {worker} step {step}"
            if worker % 2:
                assert main(["update", key, str(step)]) == 0
            else:
                transaction.remember(Fact(GLOBAL, key, str(step)), str(path))

    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(write, range(workers)))

    saved = store.load(str(path))
    assert {fact.key for fact in saved} == {
        f"worker {worker} step {step}" for worker in range(workers) for step in range(5)
    }


def test_a_file_that_is_replaced_while_it_is_looked_at_is_looked_at_again(tmp_path):
    path = tmp_path / "recall.json"
    path.write_text("{}", encoding="utf-8")
    replaced = os.stat_result((*path.lstat()[:3], 0, *path.lstat()[4:]))
    seen = [replaced, replaced, path.lstat()]

    store.refuse_unsafe_file(str(path), lambda _: seen.pop(0))

    assert seen == []
    with pytest.raises(OSError):
        store.refuse_unsafe_file(str(path), lambda _: replaced)


@pytest.mark.skipif(os.name != "posix", reason="an open file is only replaced on POSIX")
def test_a_file_that_is_replaced_right_after_it_was_opened_is_read_as_it_is_now(tmp_path):
    path, newer = tmp_path / "recall.json", tmp_path / "newer.json"
    path.write_text("old", encoding="utf-8")
    newer.write_text("new", encoding="utf-8")

    def open_and_lose(name: str, flags: int) -> int:
        descriptor = os.open(name, flags)
        if newer.exists():
            newer.replace(path)
        return descriptor

    assert store.read_private(str(path), 100, open_and_lose) == b"new"


@pytest.mark.skipif(os.name != "posix", reason="file modes are a POSIX idea")
def test_a_group_or_world_writable_folder_is_refused_for_every_mutation(tmp_path):
    folder = tmp_path / "writable"
    folder.mkdir()
    os.chmod(folder, 0o777)
    path = str(folder / "recall.json")

    with pytest.raises(OSError):
        transaction.remember(fact_for(GLOBAL, "note", "hello"), path)
    with pytest.raises(OSError):
        transaction.forget(GLOBAL, "note", path)
    with pytest.raises(OSError):
        transaction.clear(path=path)

    assert stat.S_IMODE(folder.stat().st_mode) == 0o777
    assert list(folder.iterdir()) == []
