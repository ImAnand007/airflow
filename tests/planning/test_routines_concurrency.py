import sys

import pytest

from runtime.routines import store
from runtime.routines.schema import Routine, RoutineStep


def sample(name: str) -> Routine:
    return Routine(name=name, app="com.example.editor", place="com.example.editor", lang="es",
                   steps=(RoutineStep("press", "button", "Save"),))


def test_two_writers_keep_both_saves(tmp_path):
    path = str(tmp_path / "routines.json")
    first = store.RoutineStore(path)
    second = store.RoutineStore(path)

    first.put(sample("first"))
    second.put(sample("second"))

    saved = store.RoutineStore(path)
    assert saved.get("first") is not None
    assert saved.get("second") is not None


def test_a_stale_writer_does_not_bring_back_a_deleted_routine(tmp_path):
    path = str(tmp_path / "routines.json")
    writer = store.RoutineStore(path)
    writer.put(sample("keep"))
    writer.put(sample("drop"))

    stale = store.RoutineStore(path)
    writer.remove("drop")
    stale.put(sample("new"))

    saved = store.RoutineStore(path)
    assert saved.get("drop") is None
    assert saved.get("keep") is not None
    assert saved.get("new") is not None


@pytest.mark.skipif(sys.platform == "win32", reason="fcntl is POSIX only")
def test_a_held_lock_fails_the_save_with_a_clear_error(tmp_path):
    fcntl = pytest.importorskip("fcntl")
    path = str(tmp_path / "routines.json")
    store.RoutineStore(path).put(sample("first"))

    with open(store._lock_path(path), "w", encoding="utf-8") as lock_file:
        fcntl.flock(lock_file, fcntl.LOCK_EX)
        with pytest.raises(OSError) as raised:
            store.RoutineStore(path).put(sample("second"))

    assert str(raised.value) == store.LOCK_BUSY_ERROR
