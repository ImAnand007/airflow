from __future__ import annotations

from runtime import longtask
from runtime.axtree import Snapshot
from runtime.binding import Binding
from runtime.fast import BRAIN
from runtime.live import LiveCommand
from tests.support.live_fakes import Cloud, FakeExecutor, FakeRouter, FakeSession, action
from tests.support.live_fakes import screen as screen


class RecordingCloud(Cloud):
    def __init__(self, actions=()) -> None:
        super().__init__(actions)
        self.rounds: list[object] = []

    def handle(self, transcript, lang, t0=None, **options):
        self.rounds.append(options.get("max_rounds"))
        return super().handle(transcript, lang, t0, **options)


class NotingBrain:
    def __init__(self) -> None:
        self.notes: list[list[str]] = []

    def plan(self, lang, transcript, snap, history, notes=None):
        self.notes.append(list(notes or []))
        return iter(())


class NotingCloud(Cloud):
    """A planner that reports the notes its brain is given on every turn."""

    def __init__(self, actions=()) -> None:
        super().__init__(actions)
        self.brain = NotingBrain()

    def handle(self, transcript, lang, t0=None, **options):
        history = list(options.get("history") or [])
        list(self.brain.plan(lang, transcript, options.get("first_snap"), history, ["page note"]))
        return super().handle(transcript, lang, t0, **options)


def snapshot(window="Notes") -> Snapshot:
    return Snapshot(app={"bundle_id": "com.apple.Notes", "name": "Notes"}, binding=Binding(window=window, url=""))


def live_with(table, cloud_actions=(), cloud=None) -> tuple:
    rows: list[dict] = []
    ex = FakeExecutor()
    session = FakeSession([])
    chosen = cloud if cloud is not None else Cloud(cloud_actions)
    lc = LiveCommand(session, ex, router=FakeRouter(table), log=lambda *_: None, cloud=chosen, decide=rows.append)
    return lc, ex, session, chosen, rows


def ask_again(lc: LiveCommand, text: str) -> None:
    lc.start()
    lc.pre_snap = snapshot()
    lc.finish(text, "en")


TASK_THEN_FOLLOWUP = {
    "open the settings": [(0, "task", BRAIN, None, "open the settings")],
    "now drag it": [(0, "none", BRAIN, None, "now drag it")],
}


def test_a_followup_goes_to_the_planner_instead_of_the_local_selector() -> None:
    lc, ex, session, cloud, rows = live_with(TASK_THEN_FOLLOWUP, [action("press #4")])
    lc.pre_snap = snapshot()
    lc.finish("open the settings", "en")

    ask_again(lc, "now drag it")

    assert [call[0] for call in session.calls] == []
    assert [call[0] for call in cloud.calls] == ["open the settings", "now drag it"]
    assert rows[-1]["followup"] is True


def test_a_request_the_rules_named_still_asks_the_local_selector() -> None:
    table = dict(TASK_THEN_FOLLOWUP)
    table["type hello"] = [(0, "other", BRAIN, None, "type hello")]
    lc, ex, session, cloud, rows = live_with(table, [action("press #4")])
    lc.pre_snap = snapshot()
    lc.finish("open the settings", "en")

    ask_again(lc, "type hello")

    assert "type hello" in [call[0] for call in session.calls]
    assert rows[-1]["followup"] is False


def test_a_followup_of_a_task_is_planned_with_automatic_turns() -> None:
    cloud = RecordingCloud([action("press #4")])
    lc, ex, session, cloud, rows = live_with(TASK_THEN_FOLLOWUP, cloud=cloud)
    lc.pre_snap = snapshot()
    lc.finish("open the settings", "en")

    ask_again(lc, "now drag it")

    assert isinstance(cloud.rounds[-1], longtask.AutomaticTurns)


def test_a_chain_of_followups_keeps_the_task_nature() -> None:
    table = dict(TASK_THEN_FOLLOWUP)
    table["keep going"] = [(0, "none", BRAIN, None, "keep going")]
    cloud = RecordingCloud([action("press #4")])
    lc, ex, session, cloud, rows = live_with(table, cloud=cloud)
    lc.pre_snap = snapshot()
    lc.finish("open the settings", "en")

    ask_again(lc, "now drag it")
    ask_again(lc, "keep going")

    assert isinstance(cloud.rounds[-1], longtask.AutomaticTurns)


def test_a_request_that_is_not_known_as_a_task_keeps_its_turns_while_it_advances() -> None:
    table = {"type hello": [(0, "other", BRAIN, None, "type hello")],
             "now drag it": [(0, "none", BRAIN, None, "now drag it")]}
    cloud = RecordingCloud([])
    lc, ex, session, cloud, rows = live_with(table, cloud=cloud)
    lc.pre_snap = snapshot()
    lc.finish("type hello", "en")

    ask_again(lc, "now drag it")

    assert isinstance(cloud.rounds[-1], longtask.AutomaticTurns)


def test_the_followup_planner_is_told_the_earlier_request() -> None:
    cloud = NotingCloud([action("press #4")])
    lc, ex, session, cloud, rows = live_with(TASK_THEN_FOLLOWUP, cloud=cloud)
    lc.pre_snap = snapshot()
    lc.finish("open the settings", "en")

    ask_again(lc, "now drag it")

    told = cloud.brain.notes[-1][-1]
    assert told.startswith("Earlier in this window") and "open the settings" in told
    assert cloud.brain.notes[0] == ["page note"]


def test_a_followup_that_parses_as_a_task_is_still_told_the_earlier_request() -> None:
    table = {"open the settings": [(0, "task", BRAIN, None, "open the settings")],
             "it again please": [(0, "task", BRAIN, None, "it again please")]}
    cloud = NotingCloud([action("press #4")])
    lc, ex, session, cloud, rows = live_with(table, cloud=cloud)
    lc.pre_snap = snapshot()
    lc.finish("open the settings", "en")

    ask_again(lc, "it again please")

    told = cloud.brain.notes[-1][-1]
    assert told.startswith("Earlier in this window") and "open the settings" in told
    assert rows[-1]["followup"] is False


def test_the_first_request_of_a_place_is_not_a_followup() -> None:
    lc, ex, session, cloud, rows = live_with(TASK_THEN_FOLLOWUP, [action("press #4")])
    lc.pre_snap = snapshot()

    lc.finish("now drag it", "en")

    assert rows[-1]["followup"] is False


def test_the_memory_is_dropped_when_the_window_changes() -> None:
    lc, ex, session, cloud, rows = live_with(TASK_THEN_FOLLOWUP, [action("press #4")])
    lc.pre_snap = snapshot()
    lc.finish("open the settings", "en")

    lc.start()
    lc.pre_snap = snapshot(window="Something Else")
    lc.finish("now drag it", "en")

    assert [call[0] for call in session.calls] == ["now drag it"]
    assert rows[-1]["followup"] is False
