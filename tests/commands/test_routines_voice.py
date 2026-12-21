from runtime.fast import BRAIN, READY
from runtime.live import LiveCommand
from runtime.routines import store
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


def make_live(table=None, actions=(), cloud=None):
    session = FakeSession(actions)
    session.reader = BundledReader()
    executor = FakeExecutor()
    command = LiveCommand(session, executor, router=FakeRouter(table or {}), log=lambda *_: None,
                          cloud=cloud, decide=lambda note: None)
    return command, executor, session


def save_routine(name, *steps, app="com.apple.Notes"):
    store.RoutineStore().put(Routine(name=name, app=app, place=app, lang="en", steps=tuple(steps)))


def test_a_task_saved_by_voice_runs_again_in_the_same_app(tmp_path, monkeypatch):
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

    assert executor.ran == [NOTES, NOTES]
    assert again.finished and again.error == ""


def test_a_saved_step_keeps_the_role_and_label_and_no_element_id(tmp_path, monkeypatch):
    monkeypatch.setenv("FREEFALL_ROUTINES", str(tmp_path / "routines.json"))
    text = "clear the list"
    command, executor, session = make_live({text: [(0, "other", BRAIN, None, text)]}, actions=[action("press #1")])

    command.finish(text, "en")
    command.start()
    command.finish("save this as clear list", "en")

    routine = store.RoutineStore().get("clear list")
    assert routine is not None
    assert routine.steps == (RoutineStep("press", "button", "b1"),)


def test_a_typed_word_is_stored_as_its_ordinal_and_run_back(tmp_path, monkeypatch):
    monkeypatch.setenv("FREEFALL_ROUTINES", str(tmp_path / "routines.json"))
    text = "search coffee"
    command, executor, session = make_live({text: [(0, "other", BRAIN, None, text)]},
                                           actions=[action('type #2 "coffee"')])

    command.finish(text, "en")
    command.start()
    command.finish("save this as search coffee", "en")

    routine = store.RoutineStore().get("search coffee")
    assert routine is not None and routine.steps == (RoutineStep("type", ordinal=2),)

    command.start()
    command.finish("run search coffee", "en")

    assert executor.ran == ['type "coffee"']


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
    command, executor, session = make_live()

    command.start()
    command.finish("run notes opener", "en")

    assert executor.ran == []
    assert session.calls == [("run notes opener", [])]


def test_a_step_that_no_longer_matches_hands_the_rest_to_the_planner(tmp_path, monkeypatch):
    monkeypatch.setenv("FREEFALL_ROUTINES", str(tmp_path / "routines.json"))
    save_routine("save note", RoutineStep("open_app", text="Notes"), RoutineStep("press", "button", "Save"))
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
