from types import SimpleNamespace

from runtime.addressing import Limits
from runtime.axtree import Element
from runtime.binding import Binding
from runtime.fast import BRAIN, READY
from runtime.judge.schema import Answer
from runtime.live_types import LiveReport
from runtime.routines import record, store, voice
from runtime.routines.schema import Routine, RoutineStep
from tests.commands.test_routines_voice import NOTES, make_live, routines_by_voice as routines_by_voice
from tests.commands.test_routines_voice import save_routine
from tests.support.live_fakes import Cloud, action
from tests.support.live_fakes import screen as screen


def test_a_task_without_a_saved_place_is_not_saved(tmp_path, monkeypatch):
    monkeypatch.setenv("FREEFALL_ROUTINES", str(tmp_path / "routines.json"))
    text = "open notes"
    command, executor, session = make_live({text: [(0, "open", READY, NOTES, "open notes")]})

    command.finish(text, "en")
    command.start()
    refused = command.finish("save this as notes opener", "en")

    assert refused.answer == "I cannot save that task."
    assert store.RoutineStore().get("notes opener") is None


def test_a_task_with_a_window_place_is_saved_and_replays(tmp_path, monkeypatch, screen):
    monkeypatch.setenv("FREEFALL_ROUTINES", str(tmp_path / "routines.json"))
    text = "open notes"
    command, executor, session = make_live({text: [(0, "open", READY, NOTES, "open notes")]})
    screen.app["pid"] = 123
    screen.binding = Binding("window")
    command.pre_snap = screen

    command.finish(text, "en")
    command.start()
    command.pre_snap = screen
    saved = command.finish("save this as notes opener", "en")

    assert saved.answer == 'Done, I saved this task as "notes opener".'
    routine = store.RoutineStore().get("notes opener")
    assert routine is not None and routine.steps == (RoutineStep("open_app", text="Notes"),)
    assert routine.place == "Notes"

    command.start()
    command.pre_snap = screen
    executor.ran.clear()
    command.finish("run notes opener", "en")

    assert executor.ran == [NOTES]


def test_an_action_with_its_element_identity_is_recorded_as_a_step(tmp_path, monkeypatch):
    monkeypatch.setenv("FREEFALL_ROUTINES", str(tmp_path / "routines.json"))
    text = "save the note"
    acted = action("press #1") | {"kind": "button", "label": "Save"}
    command, executor, session = make_live({text: [(0, "other", BRAIN, None, text)]}, actions=[acted])
    command.site = "https://example.test/"

    command.finish(text, "en")
    command.start()
    command.site = "https://example.test/"
    command.finish("save this as save note", "en")

    routine = store.RoutineStore().get("save note")
    assert routine is not None
    assert routine.steps == (RoutineStep("press", "button", "Save"),)


def test_a_replayed_step_that_became_risky_hands_back_without_running(tmp_path, monkeypatch, screen):
    monkeypatch.setenv("FREEFALL_ROUTINES", str(tmp_path / "routines.json"))
    save_routine("send it", RoutineStep("key", text="enter"), app="com.apple.MobileSMS", place="Inbox")
    screen.app["bundle_id"] = "com.apple.MobileSMS"
    screen.app["pid"] = 123
    screen.window = "Inbox"
    screen.binding = Binding("window")
    cloud = Cloud([action("press #1")])
    command, executor, session = make_live(cloud=cloud)

    command.finish("run send it", "en")

    assert executor.ran == []
    assert "send it" in cloud.calls[0][0]


def test_a_typed_step_replays_the_word_as_the_user_said_it(tmp_path, monkeypatch, screen):
    monkeypatch.setenv("FREEFALL_ROUTINES", str(tmp_path / "routines.json"))
    save_routine("comprar cafe",
                 RoutineStep("type", ordinal=2, target_role="textfield", target_label="Buscar"),
                 place="Notes")
    screen.add([Element(9, "AXTextField", "textfield", "Buscar")])
    screen.app["pid"] = 123
    screen.binding = Binding("window")
    command, executor, session = make_live()

    command.finish("run comprar café", "en")

    assert executor.ran == ['type #9 "café"']


class NotAddressed:
    name = "fake"

    def decide(self, questions, evidence, timeout_in_seconds):
        return [Answer(name=questions[0].name, probability=0.1)]


def test_an_unaddressed_routine_request_is_ignored_in_always_listening(tmp_path, monkeypatch):
    monkeypatch.setenv("FREEFALL_ROUTINES", str(tmp_path / "routines.json"))
    text = "open notes"
    command, executor, session = make_live({text: [(0, "open", READY, NOTES, text)]})
    command.finish(text, "en")
    command.start()
    command.addressing.mode = "always"
    command.addressing.set_judge(NotAddressed(), Limits(threshold=0.5))

    report = command.finish("save this as notes opener", "en")

    assert report.answer == ""
    assert store.RoutineStore().get("notes opener") is None


class FlippingStop:
    """A stop flag that turns set only from the given call on, to reach the check before the write."""

    def __init__(self, flip_at: int) -> None:
        self.flip_at = flip_at
        self.calls = 0

    def is_set(self) -> bool:
        self.calls += 1
        return self.calls >= self.flip_at


class RecordingStore:
    def __init__(self) -> None:
        self.written: list[Routine] = []

    def put(self, routine: Routine) -> None:
        self.written.append(routine)


class SaveRoutines(voice.Routines):
    def __init__(self, finished: record.Finished, written: RecordingStore) -> None:
        super().__init__()
        self.finished = finished
        self._written = written

    def store(self) -> RecordingStore:
        return self._written


class SaveCommand:
    def __init__(self, stop: FlippingStop) -> None:
        self.ex = SimpleNamespace(stop=stop)
        self.halted = None

    def _local_answer(self, report: LiveReport, answer: str) -> LiveReport:
        return report


def test_a_stop_before_the_write_does_not_save_the_routine(tmp_path, monkeypatch):
    monkeypatch.setenv("FREEFALL_ROUTINES", str(tmp_path / "routines.json"))
    finished = record.Finished(request="open notes", lang="en", app="com.example.app",
                               place="https://example.test/",
                               actions=(record.SessionAction('open_app "Notes"', "done"),), elements=())
    written = RecordingStore()

    voice._save(SaveCommand(FlippingStop(flip_at=2)), SaveRoutines(finished, written),
                "notes opener", "en", LiveReport())

    assert written.written == []
