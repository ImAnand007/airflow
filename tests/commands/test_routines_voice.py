import pytest

from runtime.fast import BRAIN, READY
from runtime.binding import Binding
from runtime.live import LiveCommand
from runtime.live_types import LiveReport
from runtime.routines import store, voice
from runtime.routines.schema import Routine, RoutineStep
from tests.support.live_fakes import Cloud, FakeExecutor, FakeRouter, FakeSession, action
from tests.support.live_fakes import screen as screen

NOTES = 'open_app "Notes"'


class BundledReader:
    """The front app a saved routine is checked against, with the bundle id the executor needs."""

    def front(self):
        return {"name": "Notes", "path": "/Applications/Notes.app", "bundle_id": "com.apple.Notes"}

    def pump(self, seconds):
        return None


SHIPPED_SWITCH = voice.is_enabled


@pytest.fixture(autouse=True)
def routines_by_voice(monkeypatch):
    monkeypatch.setattr(voice, "is_enabled", lambda: True)


def make_live(table=None, actions=(), cloud=None):
    session = FakeSession(actions)
    session.reader = BundledReader()
    executor = FakeExecutor()
    command = LiveCommand(session, executor, router=FakeRouter(table or {}), log=lambda *_: None,
                          cloud=cloud, decide=lambda note: None)
    return command, executor, session


def save_routine(name, *steps, app="com.apple.Notes", place=None):
    store.RoutineStore().put(Routine(name=name, app=app, place=place or app, lang="en", steps=tuple(steps)))


def test_an_app_only_recording_does_not_replay_without_a_saved_place(tmp_path, monkeypatch):
    monkeypatch.setenv("FREEFALL_ROUTINES", str(tmp_path / "routines.json"))
    text = "open notes"
    command, executor, session = make_live({text: [(0, "open", READY, NOTES, "open notes")]})

    command.finish(text, "en")
    command.start()
    saved = command.finish("save this as notes opener", "en")

    assert saved.answer == 'Done, I saved this task as "notes opener".'
    routine = store.RoutineStore().get("notes opener")
    assert routine is not None and routine.steps == (RoutineStep("open_app", text="Notes"),)

    command.start()
    again = command.finish("run notes opener", "en")

    assert executor.ran == [NOTES]
    assert again.finished and "planner" in again.error.lower()


def test_a_saved_step_without_its_execution_snapshot_hands_back(tmp_path, monkeypatch):
    monkeypatch.setenv("FREEFALL_ROUTINES", str(tmp_path / "routines.json"))
    text = "clear the list"
    command, executor, session = make_live({text: [(0, "other", BRAIN, None, text)]}, actions=[action("press #1")])

    command.finish(text, "en")
    command.start()
    command.finish("save this as clear list", "en")

    routine = store.RoutineStore().get("clear list")
    assert routine is not None
    assert routine.steps == (RoutineStep("planner"),)


def test_typing_without_its_execution_snapshot_is_not_recorded_as_a_target(tmp_path, monkeypatch):
    monkeypatch.setenv("FREEFALL_ROUTINES", str(tmp_path / "routines.json"))
    text = "search coffee"
    command, executor, session = make_live({text: [(0, "other", BRAIN, None, text)]},
                                           actions=[action('type #2 "coffee"')])

    command.finish(text, "en")
    command.start()
    command.finish("save this as search coffee", "en")

    routine = store.RoutineStore().get("search coffee")
    assert routine is not None and routine.steps == (RoutineStep("planner"),)

    command.start()
    command.finish("run search coffee", "en")

    assert executor.ran == []


def test_a_risky_task_is_not_saved(tmp_path, monkeypatch):
    monkeypatch.setenv("FREEFALL_ROUTINES", str(tmp_path / "routines.json"))
    text = "clear everything"
    command, executor, session = make_live({text: [(0, "other", BRAIN, None, text)]},
                                           actions=[action("key cmd+delete")])

    command.finish(text, "en")
    command.start()
    report = command.finish("save this as clear all", "en")

    assert report.answer == "I cannot save that task."
    assert store.RoutineStore().get("clear all") is None


def test_saving_with_nothing_finished_says_so(tmp_path, monkeypatch):
    monkeypatch.setenv("FREEFALL_ROUTINES", str(tmp_path / "routines.json"))
    command, executor, session = make_live()

    command.start()
    report = command.finish("save this as empty one", "en")

    assert report.answer == "I have no finished task to save."
    assert executor.ran == []


def test_saving_in_spanish_confirms_in_spanish(tmp_path, monkeypatch):
    monkeypatch.setenv("FREEFALL_ROUTINES", str(tmp_path / "routines.json"))
    text = "abrí notas"
    command, executor, session = make_live({text: [(0, "open", READY, NOTES, "abrí notas")]})

    command.finish(text, "es")
    command.start()
    report = command.finish("guardá esto como abrir notas", "es")

    assert report.answer == 'Listo, guardé esta tarea como "abrir notas".'
    assert store.RoutineStore().get("abrir notas") is not None


def test_running_an_unknown_name_says_so(tmp_path, monkeypatch):
    monkeypatch.setenv("FREEFALL_ROUTINES", str(tmp_path / "routines.json"))
    command, executor, session = make_live()

    command.start()
    report = command.finish("run nothing here", "en")

    assert report.answer == 'I have no routine called "nothing here".'
    assert executor.ran == []


def test_a_routine_of_another_app_is_left_to_the_planner(tmp_path, monkeypatch):
    monkeypatch.setenv("FREEFALL_ROUTINES", str(tmp_path / "routines.json"))
    save_routine("notes opener", RoutineStep("open_app", text="Notes"), app="com.apple.Other")
    cloud = Cloud([action("press #1")])
    command, executor, session = make_live(cloud=cloud)

    command.start()
    command.finish("run notes opener", "en")

    assert executor.ran == []
    assert "notes opener" in cloud.calls[0][0]
    assert "open_app Notes" in cloud.calls[0][0]


def test_a_step_that_no_longer_matches_hands_the_rest_to_the_planner(tmp_path, monkeypatch, screen):
    monkeypatch.setenv("FREEFALL_ROUTINES", str(tmp_path / "routines.json"))
    save_routine("save note", RoutineStep("open_app", text="Notes"), RoutineStep("press", "button", "Save"),
                 place="Notes")
    screen.app["pid"] = 123
    screen.binding = Binding("window")
    cloud = Cloud([action("press #1")])
    command, executor, session = make_live(cloud=cloud)

    command.start()
    report = command.finish("run save note", "en")

    assert executor.ran == [NOTES]
    assert cloud.calls[0][1] == [NOTES]
    assert "step" in cloud.calls[0][0].lower()
    assert "press button save" in cloud.calls[0][0].lower()
    assert session.calls == []


def test_the_stop_flag_ends_a_replay_at_once(tmp_path, monkeypatch):
    monkeypatch.setenv("FREEFALL_ROUTINES", str(tmp_path / "routines.json"))
    save_routine("notes twice", RoutineStep("open_app", text="Notes"), RoutineStep("open_app", text="Notes"))
    command, executor, session = make_live()

    command.start()
    command.ex.stop.set()
    command.finish("run notes twice", "en")

    assert executor.ran == []


def test_a_stopped_save_does_not_write_a_routine(tmp_path, monkeypatch):
    monkeypatch.setenv("FREEFALL_ROUTINES", str(tmp_path / "routines.json"))
    text = "open notes"
    command, executor, session = make_live({text: [(0, "open", READY, NOTES, text)]})
    command.finish(text, "en")
    command.start()
    command.ex.stop.set()

    command.finish("save this as notes opener", "en")

    assert store.RoutineStore().get("notes opener") is None


def test_voice_save_preserves_routines_added_after_an_earlier_save(tmp_path, monkeypatch):
    monkeypatch.setenv("FREEFALL_ROUTINES", str(tmp_path / "routines.json"))
    text = "open notes"
    command, executor, session = make_live({text: [(0, "open", READY, NOTES, text)]})
    command.finish(text, "en")
    command.start()
    command.finish("save this as first", "en")
    save_routine("external", RoutineStep("open_app", text="Notes"))
    command.start()

    command.finish("save this as second", "en")

    assert {routine.name for routine in store.RoutineStore().items()} == {"first", "external", "second"}


def test_a_planner_marker_hands_back_the_routine_name(tmp_path, monkeypatch):
    monkeypatch.setenv("FREEFALL_ROUTINES", str(tmp_path / "routines.json"))
    save_routine("organize folders", RoutineStep("planner"))
    cloud = Cloud([action("press #1")])
    command, executor, session = make_live(cloud=cloud)

    command.finish("run organize folders", "en")

    assert "organize folders" in cloud.calls[0][0]
    assert "original request was not stored" in cloud.calls[0][0].lower()


def test_a_routine_request_reconciles_before_draining_superseded_actions(tmp_path, monkeypatch):
    monkeypatch.setenv("FREEFALL_ROUTINES", str(tmp_path / "routines.json"))
    text = "run saved task"
    save_routine("saved task", RoutineStep("planner"))
    cloud = Cloud([action("press #1")])
    command, executor, session = make_live({text: [(0, "task", BRAIN, None, text)]}, cloud=cloud)
    command.fired[0] = NOTES
    command.fired_text[0] = "open notes"
    ticket = command.revision.ticket(0)

    class QueuedAction:
        def result(self):
            if command.revision.is_current(ticket):
                executor.ran.append(NOTES)

    command._pending.append(QueuedAction())
    command.finish(text, "en")

    assert executor.ran == []


def test_a_routine_does_not_replay_on_a_different_site(tmp_path, monkeypatch, screen):
    monkeypatch.setenv("FREEFALL_ROUTINES", str(tmp_path / "routines.json"))
    routine = Routine("visit", "com.apple.Notes", "https://first.test/", "en",
                      (RoutineStep("key", text="enter"),))
    store.RoutineStore().put(routine)
    screen.app["pid"] = 123
    screen.binding = Binding("window", page="document", url="https://other.test/")
    cloud = Cloud([action("press #1")])
    command, executor, session = make_live(cloud=cloud)

    command.finish("run visit", "en")

    assert executor.ran == []
    assert "visit" in cloud.calls[0][0]


def test_a_routine_stops_if_the_window_changes_between_steps(tmp_path, monkeypatch, screen):
    monkeypatch.setenv("FREEFALL_ROUTINES", str(tmp_path / "routines.json"))
    routine = Routine("visit", "com.apple.Notes", "https://first.test/", "en",
                      (RoutineStep("key", text="enter"), RoutineStep("key", text="cmd+l")))
    store.RoutineStore().put(routine)
    screen.app["pid"] = 123
    screen.binding = Binding("first window", page="document", url="https://first.test/")

    class ChangingExecutor(FakeExecutor):
        def run(self, action, snapshot, lang, wait=True):
            result = super().run(action, snapshot, lang, wait)
            screen.binding = Binding("another window", page="document", url="https://first.test/")
            return result

    session, executor = FakeSession(), ChangingExecutor()
    session.reader = BundledReader()
    cloud = Cloud([action("press #1")])
    command = LiveCommand(session, executor, router=FakeRouter({}), log=lambda *_: None,
                          cloud=cloud, decide=lambda note: None)

    command.finish("run visit", "en")

    assert executor.ran == ["key enter"]
    assert "visit" in cloud.calls[0][0]



def test_routines_by_voice_are_off_as_shipped(tmp_path, monkeypatch):
    monkeypatch.setenv("FREEFALL_ROUTINES", str(tmp_path / "routines.json"))
    monkeypatch.setattr(voice, "is_enabled", SHIPPED_SWITCH)
    command, executor, _ = make_live()

    turn = voice.turn(command, "guardá esto como prueba", "es", LiveReport())

    assert voice.is_enabled() is False
    assert turn.report is None and turn.steps is None
    assert executor.ran == []
    assert not (tmp_path / "routines.json").exists()
