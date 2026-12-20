from runtime.routines import store
from runtime.routines.__main__ import main
from runtime.routines.schema import Routine, RoutineStep


def routine(name="save it") -> Routine:
    return Routine(name=name, app="com.example.editor", place="com.example.editor", lang="es",
                   steps=(RoutineStep("press", "button", "Save"),))


def test_list_prints_every_saved_routine(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("FREEFALL_ROUTINES", str(tmp_path / "routines.json"))
    store.RoutineStore().put(routine())

    assert main(["list"]) == 0
    assert capsys.readouterr().out.strip() == "save it\tcom.example.editor\t1"


def test_show_prints_the_steps_of_one_routine(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("FREEFALL_ROUTINES", str(tmp_path / "routines.json"))
    store.RoutineStore().put(routine())

    assert main(["show", "Save It"]) == 0
    assert capsys.readouterr().out.strip() == "press button Save"


def test_show_of_an_unknown_name_fails(tmp_path, monkeypatch):
    monkeypatch.setenv("FREEFALL_ROUTINES", str(tmp_path / "routines.json"))

    assert main(["show", "nothing"]) == 1


def test_remove_drops_the_routine_and_then_fails(tmp_path, monkeypatch):
    monkeypatch.setenv("FREEFALL_ROUTINES", str(tmp_path / "routines.json"))
    store.RoutineStore().put(routine())

    assert main(["remove", "save it"]) == 0
    assert main(["remove", "save it"]) == 1
