from runtime.live_types import LiveReport
from runtime.routines import voice
from tests.commands.test_routines_voice import SHIPPED_SWITCH, make_live


def test_routines_by_voice_are_off_as_shipped(tmp_path, monkeypatch):
    monkeypatch.setenv("FREEFALL_ROUTINES", str(tmp_path / "routines.json"))
    monkeypatch.setattr(voice, "is_enabled", SHIPPED_SWITCH)
    command, executor, _ = make_live()

    turn = voice.turn(command, "guardá esto como prueba", "es", LiveReport())

    assert voice.is_enabled() is False
    assert turn.report is None and turn.steps is None
    assert executor.ran == []
    assert not (tmp_path / "routines.json").exists()
