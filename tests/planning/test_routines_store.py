import json
import os
import stat

from runtime.routines import store
from runtime.routines.schema import Routine, RoutineStep


def sample(name="save it", step=RoutineStep("press", "button", "Save")) -> Routine:
    return Routine(name=name, app="com.example.editor", place="com.example.editor", lang="es",
                   steps=(step,))


def test_a_routine_round_trips_through_the_file(tmp_path):
    path = tmp_path / "routines.json"
    store.RoutineStore(str(path)).put(sample())

    again = store.RoutineStore(str(path))
    saved = again.get("Save It")

    assert saved is not None and saved.name == "save it"
    assert saved.steps == (RoutineStep("press", "button", "Save"),)
    assert saved.made and saved.last


def test_a_new_tab_step_round_trips_through_the_file(tmp_path):
    path = tmp_path / "routines.json"
    step = RoutineStep("open_url", text="https://example.com/x", opens_in_new_tab=True)
    store.RoutineStore(str(path)).put(sample(step=step))

    saved = store.RoutineStore(str(path)).get("save it")

    assert saved is not None and saved.steps == (step,)


def test_a_put_replaces_the_routine_of_the_same_name(tmp_path):
    path = tmp_path / "routines.json"
    first = store.RoutineStore(str(path))
    first.put(sample(step=RoutineStep("press", "button", "Save")))
    first.put(sample(step=RoutineStep("press", "button", "Cancel")))

    assert len(first.items()) == 1
    assert first.get("save it").steps == (RoutineStep("press", "button", "Cancel"),)


def test_remove_drops_one_routine(tmp_path):
    path = tmp_path / "routines.json"
    store.RoutineStore(str(path)).put(sample())

    assert store.RoutineStore(str(path)).remove("SAVE IT") is True
    assert store.RoutineStore(str(path)).remove("save it") is False
    assert store.RoutineStore(str(path)).get("save it") is None


def test_the_file_is_owner_only_and_written_atomically(tmp_path):
    path = tmp_path / "routines.json"
    store.RoutineStore(str(path)).put(sample())

    assert stat.S_IMODE(os.stat(path).st_mode) == store.FILE_MODE
    leftovers = sorted(p.name for p in tmp_path.iterdir() if not p.name.endswith(store.LOCK_SUFFIX))
    assert leftovers == ["routines.json"]


def test_at_most_fifty_routines_are_kept(tmp_path):
    path = tmp_path / "routines.json"
    writer = store.RoutineStore(str(path))
    for index in range(store.MAX_ROUTINES + 5):
        writer.put(sample(name=f"routine {index}"))

    again = store.RoutineStore(str(path))
    assert len(again.items()) == store.MAX_ROUTINES
    assert again.get("routine 0") is None
    assert again.get("routine 5") is not None


def test_a_missing_or_broken_file_is_an_empty_store(tmp_path):
    path = tmp_path / "routines.json"
    assert store.RoutineStore(str(path)).items() == []

    path.write_text("{ not json", encoding="utf-8")
    assert store.RoutineStore(str(path)).items() == []

    path.write_text(json.dumps({"version": 99, "routines": []}), encoding="utf-8")
    assert store.RoutineStore(str(path)).items() == []


def test_a_malformed_entry_is_skipped_not_fatal(tmp_path):
    path = tmp_path / "routines.json"
    path.write_text(json.dumps({"version": store.VERSION, "routines": [
        {"name": "uno", "steps": [{"verb": "press", "role": "button", "label": "Save"}]},
        "not a routine",
        {"name": "", "steps": []},
    ]}), encoding="utf-8")

    items = store.RoutineStore(str(path)).items()

    assert [routine.name for routine in items] == ["uno"]


def test_a_malformed_step_is_not_skipped_ahead_to_a_later_action(tmp_path):
    path = tmp_path / "routines.json"
    path.write_text(json.dumps({"version": store.VERSION, "routines": [
        {"name": "one", "steps": [None, {"verb": "key", "text": "enter"}]},
    ]}), encoding="utf-8")

    routine = store.RoutineStore(str(path)).get("one")

    assert routine is not None and routine.steps[0] == RoutineStep("planner")


def test_the_path_is_the_argument_then_the_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("FREEFALL_ROUTINES", str(tmp_path / "env.json"))

    assert store.RoutineStore().path == str(tmp_path / "env.json")
    assert store.RoutineStore(str(tmp_path / "given.json")).path == str(tmp_path / "given.json")
