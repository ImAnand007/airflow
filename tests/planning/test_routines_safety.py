from runtime.fast import READY
from runtime.routines import store
from tests.commands.test_routines_voice import NOTES, make_live, routines_by_voice as routines_by_voice
from tests.support.live_fakes import screen as screen


def test_a_halted_save_does_not_write_a_routine(tmp_path, monkeypatch):
    monkeypatch.setenv("FREEFALL_ROUTINES", str(tmp_path / "routines.json"))
    text = "open notes"
    command, executor, session = make_live({text: [(0, "open", READY, NOTES, text)]})
    command.finish(text, "en")
    command.start()
    command.halted = "earlier action failed"

    command.finish("save this as notes opener", "en")

    assert store.RoutineStore().get("notes opener") is None


def test_voice_save_does_not_restore_a_routine_removed_elsewhere(tmp_path, monkeypatch):
    monkeypatch.setenv("FREEFALL_ROUTINES", str(tmp_path / "routines.json"))
    text = "open notes"
    command, executor, session = make_live({text: [(0, "open", READY, NOTES, text)]})
    command.site = "https://example.test/"
    command.finish(text, "en")
    command.start()
    command.site = "https://example.test/"
    command.finish("save this as first", "en")
    assert store.RoutineStore().remove("first")
    command.start()
    command.site = "https://example.test/"

    command.finish("save this as second", "en")

    assert {routine.name for routine in store.RoutineStore().items()} == {"second"}
