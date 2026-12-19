from __future__ import annotations

from runtime.actions import Action, parse
from runtime.axtree import Element, Snapshot
from runtime.binding import Binding
from runtime.escalation import DEFAULT_MODEL, ESCALATION_MODEL
from runtime.executor import DONE, Result
from runtime.planner import Call
from runtime.progress.goals import Goal, Outcome, parse_goal
from runtime.progress.screen import Screen
from runtime.progress.tracker import Progress, STUCK, UNOBSERVABLE, UNVERIFIED
from runtime.revision import Reply
from runtime.safety import StopFlag
from runtime.session import Report, Session


class Planner:
    cloud = True

    def __init__(self, replies: list[str]) -> None:
        self.replies = iter(replies)
        self.histories: list[list[str]] = []
        self.last = Call(provider="fake", model="fake")

    def plan(self, language: str, transcript: str, snapshot: Snapshot, history: list[str]) -> list[Action]:
        self.histories.append(list(history))
        self.last = Call(provider="fake", model="fake")
        return parse(next(self.replies, "done"))


class MovablePlanner(Planner):
    cloud = True
    provider = "openrouter"
    model = DEFAULT_MODEL

    def __init__(self, replies: list[str]) -> None:
        super().__init__(replies)
        self.escalated: str | None = None
        self.escalations: list[str] = []

    def escalate(self, model: str) -> None:
        self.escalated = model
        self.escalations.append(model)

    def restore(self) -> None:
        self.escalated = None


class Worker:
    dry_run = False

    def __init__(self) -> None:
        self.stop = StopFlag()
        self.lines: list[str] = []

    def run(self, action: Action, snapshot: Snapshot, language: str) -> Result:
        self.lines.append(action.line())
        return Result(DONE, action.line())

    def pump(self, seconds: float) -> None:
        return None


class Stage(Session):
    """A session whose reads come from a list of screens and window titles."""

    def __init__(self, screens: list[list[str]], brain: Planner, titles: list[str] | None = None) -> None:
        self.screens = screens
        self.titles = titles or []
        self.reads = 0
        self.reader = self.ex = Worker()
        self.brain = brain
        self.max_rounds = 12
        self.settle_s = self.generation = 0
        self.watches = None

    def log(self, message: str) -> None:
        return None

    def _read_front(self, heard: object) -> Snapshot:
        self.reads += 1
        texts = self.screens[min(len(self.ex.lines), len(self.screens) - 1)]
        window = self.titles[min(self.reads - 1, len(self.titles) - 1)] if self.titles else ""
        elements = [Element(index, "AXButton", "button", str(index), handle=index) for index in range(1, 8)]
        return Snapshot(app={"bundle_id": "test", "pid": 1}, window=window, texts=texts,
                        elements=elements, binding=Binding("game"))

    def _window_only(self) -> Snapshot:
        return self._read_front(None)

    def _write(self, report: Report) -> None:
        return None


class SlowCounter(Stage):
    def _read_front(self, heard: object) -> Snapshot:
        if len(self.brain.histories) == 2:
            self.screens = [["Counter: 12"]]
        return super()._read_front(heard)


def titles_for(count: int) -> list[str]:
    return [f"Loading {index}" for index in range(1, count + 1)]


def test_a_cosmetic_window_title_change_does_not_credit_the_step() -> None:
    replay = Stage([["Start"], ["Start"], ["Start"]], Planner(["press #1\ndone", "done"]), titles=titles_for(3))

    report = replay.handle("Try", "en")

    assert not report.finished and report.error == UNVERIFIED
    assert report.no_effect_steps == 1
    assert replay.ex.lines == ["press #1"]


def test_switching_between_same_app_windows_with_identical_content_is_a_change() -> None:
    before = Screen.read(Snapshot(app={"pid": 1}, window="Document", texts=["Start"],
                                  binding=Binding([1])), None)
    after = Screen.read(Snapshot(app={"pid": 1}, window="Document", texts=["Start"],
                                 binding=Binding([2])), None)

    assert before.change(after) == "The window or dialog changed."


def test_renaming_a_document_with_unchanged_content_is_a_change() -> None:
    before = Snapshot(app={"pid": 1}, window="draft.txt", texts=["Start"], binding=Binding(1))
    after = Snapshot(app={"pid": 1}, window="report.txt", texts=["Start"], binding=Binding(1))
    report = Report(lang="en", transcript="Try")
    history: list[str] = []
    progress = Progress(report, history, None)

    assert progress.observe(before)
    progress.applied(Action("press", target=1, raw="press #1"))
    assert progress.observe(after)

    assert report.no_effect_steps == 0
    assert history == ["The window title changed. Inspect the latest window."]


def test_a_document_title_dirty_marker_and_counter_do_not_credit_the_step() -> None:
    before = Screen.read(Snapshot(app={"pid": 1}, window="draft1.txt", binding=Binding(1)), None)
    after = Screen.read(Snapshot(app={"pid": 1}, window="draft2.txt *", binding=Binding(1)), None)

    assert before.change(after) == ""


def test_a_page_title_change_is_not_treated_as_a_document_rename() -> None:
    before = Screen.read(Snapshot(app={"pid": 1}, window="draft.txt", binding=Binding(1, page=2)), None)
    after = Screen.read(Snapshot(app={"pid": 1}, window="report.txt", binding=Binding(1, page=2)), None)

    assert before.change(after) == ""


def test_a_missing_binding_does_not_fabricate_a_window_or_title_change() -> None:
    before = Screen.read(Snapshot(app={"pid": 1}, window="draft.txt", binding=Binding(1)), None)
    after = Screen.read(Snapshot(app={"pid": 1}, window="report.txt"), None)

    assert before.change(after) == ""


def test_a_dialog_opening_is_still_a_change() -> None:
    before = Screen.read(Snapshot(app={"bundle_id": "test", "pid": 1}, window="Doc", texts=["Start"]), None)
    after = Screen.read(Snapshot(app={"bundle_id": "test", "pid": 1}, window="Doc", dialog="sheet",
                                 texts=["Start"]), None)

    assert before.change(after) == "The window or dialog changed."


def test_a_repeated_no_effect_step_ends_the_task_even_when_the_title_keeps_changing() -> None:
    replay = Stage([["Start"]], Planner(["press #1"] * 8), titles=titles_for(11))

    report = replay.handle("Try", "en")

    assert report.error == STUCK and not report.finished
    assert replay.ex.lines == ["press #1"] * 3


def test_a_board_that_only_changes_its_title_still_stops_the_game() -> None:
    replay = Stage([["64"]], Planner(["key left"] * 8), titles=titles_for(11))

    report = replay.handle("Play until there is a 128 tile", "en")

    assert report.error == STUCK and not report.finished
    assert replay.ex.lines == ["key left"] * 3


def test_a_chain_of_actions_that_changed_nothing_does_not_finish_on_done() -> None:
    replay = Stage([["Start"], ["Start"], ["Start"]], Planner(["press #1\npress #2\ndone", "done"]))

    report = replay.handle("Try", "en")

    assert not report.finished and report.error == UNVERIFIED
    assert replay.ex.lines == ["press #1", "press #2"]


def test_the_128_tile_stops_play_before_the_next_key() -> None:
    replay = Stage([["64", "64"], ["128"]], Planner(["key left\nkey down"]))

    report = replay.handle("Play until there is a 128 tile", "en")

    assert report.finished and replay.ex.lines == ["key left"]
    assert len(replay.brain.histories) == 1


def test_a_score_that_contains_the_tile_number_does_not_end_the_game() -> None:
    goal = parse_goal("Play until there is a 128 tile", "en")
    snapshot = Snapshot(app={"bundle_id": "test"}, texts=["Score: 128", "1128"])

    assert goal is not None and goal.inspect(snapshot) == Outcome.PENDING


def test_a_hidden_tile_does_not_end_the_game() -> None:
    goal = parse_goal("Play until there is a 128 tile", "en")
    snapshot = Snapshot(app={"bundle_id": "test"}, elements=[
        Element(1, "AXStaticText", "statictext", "128", offscreen=True),
        Element(2, "AXStaticText", "statictext", "128", secure=True),
    ])

    assert goal is not None and goal.inspect(snapshot) == Outcome.UNKNOWN


def test_a_delayed_counter_still_reaches_the_goal_while_the_title_changes() -> None:
    replay = SlowCounter([["Counter: 11"]], Planner(["press #1", "wait", "press #1"]), titles=titles_for(3))

    report = replay.handle("Press until the counter says 12", "en")

    assert report.finished and report.no_effect_steps == 0
    assert replay.ex.lines == ["press #1"]


def test_a_list_of_identical_rows_that_stops_moving_ends_as_unobservable() -> None:
    report = Report(lang="en", transcript="scroll down until the end of the list")
    progress = Progress(report, [], Goal("", (), ends_at_list_end=True))
    scroll = Action("scroll", text="down", raw="scroll down")
    rows = Snapshot(app={"bundle_id": "test"}, elements=[
        Element(index, "AXRow", "row", "item") for index in range(1, 4)
    ])

    assert progress.observe(rows)
    progress.applied(scroll)
    assert progress.observe(rows)
    progress.applied(scroll)

    assert not progress.observe(rows)
    assert report.error == UNOBSERVABLE and not report.finished


def test_a_reply_sent_again_runs_each_line_once() -> None:
    reply = Reply(1, None)
    first = parse("press #1")[0].at(0)
    second = parse("press #2")[0].at(1)

    lines = list(reply.once(iter([first, second, first, second])))

    assert [action.line() for action in lines] == ["press #1", "press #2"]
    assert [action.line() for action in reply.sent_again] == ["press #1", "press #2"]


def test_two_no_effect_steps_ask_for_the_upgrade_while_the_title_changes() -> None:
    brain = MovablePlanner(["press #1"] * 6)
    replay = Stage([["Start"]], brain, titles=titles_for(11))

    replay.handle("Try", "en")

    assert brain.escalations == [ESCALATION_MODEL]
