import pytest

from runtime.actions import Action, parse
from runtime.axtree import Element, Snapshot
from runtime.binding import Binding
from runtime.executor import DONE, STALE, Result
from runtime.longtask import STEP_LIMIT, Budget
from runtime.look import Picture
from runtime.planner import Call
from runtime.progress.tracker import STUCK, UNVERIFIED
from runtime.safety import StopFlag
from runtime.session import FrontContext, Report, Session


class RecordingPlanner:
    cloud = True

    def __init__(self, replies: list[str]) -> None:
        self.replies = iter(replies)
        self.histories: list[list[str]] = []
        self.last = Call()

    def plan(self, language: str, transcript: str, snapshot: Snapshot, history: list[str]) -> list[Action]:
        self.histories.append(history.copy())
        self.last = Call(provider="fake", model="fake")
        return parse(next(self.replies, "done"))


class Recorder:
    dry_run = False

    def __init__(self) -> None:
        self.stop = StopFlag()
        self.lines: list[str] = []

    def run(self, action: Action, snapshot: Snapshot, language: str) -> Result:
        self.lines.append(action.line())
        return Result(DONE, action.line())

    def pump(self, seconds: float) -> None:
        return None


class Replay(Session):
    def __init__(self, screens: list[list[str]], replies: list[str]) -> None:
        self.screens = screens
        self.reader = self.ex = Recorder()
        self.brain = RecordingPlanner(replies)
        self.max_rounds = 12
        self.settle_s = self.generation = 0
        self.watches = None

    def log(self, message: str) -> None:
        return None

    def _read_front(self, heard: object) -> Snapshot:
        texts = self.screens[min(len(self.ex.lines), len(self.screens) - 1)]
        elements = [Element(index, "AXButton", "button", str(index), handle=index) for index in range(1, 20)]
        elements.append(Element(20, "AXGroup", "group", "Board", focused=True, handle="board"))
        return Snapshot(app={"bundle_id": "test", "pid": 1}, texts=texts, elements=elements, binding=Binding("game"))

    def _window_only(self) -> Snapshot:
        return self._read_front(None)

    def _write(self, report: Report) -> None:
        return None


def test_limits_apply_before_and_after_lengthening_a_request() -> None:
    budget = Budget(4, 16)
    assert budget.is_spent(1800, 0) and budget.is_spent(0, 1)

    budget.lengthen()

    assert budget.pictures == budget.rounds
    assert budget.is_spent(1800, 0) and budget.is_spent(0, 1)


def test_a_counter_stops_the_request_before_another_press_in_the_same_reply() -> None:
    replay = Replay([["Counter: 11"], ["Counter: 12"]], ["press #1\nkey right\ndone"])

    report = replay.handle("Press add until the counter says 12", "en")

    assert report.finished and replay.ex.lines == ["press #1"]


@pytest.mark.parametrize("language, command, initial", [
    ("es", "Jugá al 2048 hasta que haya un 128", ["64", "64"]),
    ("en", "Play until there is a 128", ["Score: 128", "1128"]),
])
def test_only_the_requested_tile_ends_play(language: str, command: str, initial: list[str]) -> None:
    replay = Replay([initial, ["128"]], ["key left", "key down"])

    report = replay.handle(command, language)

    assert report.finished and replay.ex.lines == ["key left"]
    assert len(replay.brain.histories) == 1


def test_an_unobservable_goal_never_starts_a_game() -> None:
    replay = Replay([[]], ["key left"])

    report = replay.handle("Play 2048 until there is a 128", "en")

    assert report.error and not report.finished
    assert not replay.ex.lines


def test_done_after_an_unchanged_screen_gets_one_correction_and_then_stops() -> None:
    replay = Replay([["No results"]], ["press #1\ndone", "done"])

    report = replay.handle("Search", "en")

    assert len(replay.brain.histories) == 2
    assert "nothing changed" in " ".join(replay.brain.histories[1]).lower()
    assert not report.finished and report.error and report.no_effect_steps == 1


def test_a_different_step_can_recover_after_the_previous_one_changed_nothing() -> None:
    replay = Replay([["Start"], ["Start"], ["Completed"]], ["press #1\ndone", "press #2\ndone"])

    report = replay.handle("Start", "en")

    assert report.finished and report.no_effect_steps == 1
    assert replay.ex.lines == ["press #1", "press #2"]


def test_screen_changes_are_reported_without_copying_content_into_the_history() -> None:
    replay = Replay([["Empty"], ["Private label"]], ["press #1", "done"])

    report = replay.handle("Check the result", "en")

    assert report.finished
    feedback = " ".join(replay.brain.histories[1])
    assert "text" in feedback and "Private label" not in feedback


@pytest.mark.parametrize("texts, measured", [(["Start"], 1), ([], 0)])
def test_a_replan_after_a_stale_target_is_the_correction(texts: list[str], measured: int) -> None:
    replay = Replay([["Before"], texts], ['key right\ntype "guess"\npress #1', "done"])
    planned = replay._read_front(None)
    planned.elements[0].handle = "original-button"

    report = replay.handle("Submit a guess", "en", first_snap=planned)

    assert replay.ex.lines == ["key right", 'type "guess"']
    assert report.actions[-1]["status"] == STALE
    assert report.no_effect_steps == measured and report.error == UNVERIFIED
    assert len(replay.brain.histories) == 2 and not report.finished


@pytest.mark.parametrize("reply", ["press #1", "press #1\ndone"])
def test_an_unknown_effect_is_neither_success_nor_a_measured_no_effect(reply: str) -> None:
    replay = Replay([[]], [reply, "done"])

    report = replay.handle("Submit", "en")

    assert not report.finished and report.error == UNVERIFIED
    assert report.no_effect_steps == 0


@pytest.mark.parametrize("dismissed", [False, True])
def test_a_rejected_guess_is_not_evidence_of_completion(dismissed: bool) -> None:
    class Guess(Replay):
        def _read_front(self, heard: object) -> Snapshot:
            if dismissed and len(self.brain.histories) == 2:
                self.screens = [["Guess"]]
            return super()._read_front(heard)

    replies = ["key return", "wait", "done"] if dismissed else ["key return\ndone", "done"]
    replay = Guess([["Guess"], ["Not in word list"]], replies)

    report = replay.handle("Submit a valid guess", "en")

    assert report.error == UNVERIFIED and not report.finished
    assert "rejected" in " ".join(replay.brain.histories[-1]).lower()


@pytest.mark.parametrize("period", [1, 2, 3])
@pytest.mark.parametrize("unchanged", [False, True])
def test_cycles_count_unchanged_steps_and_give_repeat_feedback(period: int, unchanged: bool) -> None:
    screens = [["Start"]] if unchanged else [[str(index)] for index in range(period)] * 4
    replay = Replay(screens, [f"press #{index + 1}" for index in range(period)] * 4)

    report = replay.handle("Try", "en")

    assert report.error == STUCK and not report.finished
    assert report.no_effect_steps == (3 * period if unchanged or period == 1 else 0)
    assert len(replay.ex.lines) == 3 * period
    assert "2 times" in " ".join(replay.brain.histories[2 * period])


def test_a_third_attempt_that_changes_the_screen_is_not_a_cycle() -> None:
    replay = Replay([["Start"]] * 3 + [["Complete"]], ["press #1"] * 3 + ["done"])

    report = replay.handle("Try", "en")

    assert report.finished and not report.repeated and report.no_effect_steps == 2


def test_the_last_budgeted_step_can_reach_the_goal_without_another_plan() -> None:
    replay = Replay([["Counter: 1"], ["Counter: 2"]], ["press #1"])

    report = replay.handle("Press until the counter says 2", "en", max_rounds=1)

    assert report.finished and not report.error and len(replay.brain.histories) == 1


class SlowCounter(Replay):
    def _read_front(self, heard: object) -> Snapshot:
        if len(self.brain.histories) == 2:
            self.screens = [["Counter: 12"]]
        return super()._read_front(heard)


def test_waiting_for_a_slow_counter_does_not_repeat_the_press() -> None:
    replay = SlowCounter([["Counter: 11"]], ["press #1", "wait", "press #1"])

    report = replay.handle("Press until the counter says 12", "en")

    assert report.finished and replay.ex.lines == ["press #1"]
    assert report.no_effect_steps == 0


class CanvasReplay(Replay):
    def recognize(self, image: bytes) -> list[tuple[str, list[float]]]:
        assert image == (b"after" if self.ex.lines else b"before")
        label = "128" if self.ex.lines else "64"
        return [("128", [0.1, 0, 0.05, 0.02]), ("Score: 128", [0.4, 0.2, 0.1, 0.1]), (label, [0.4, 0.5, 0.1, 0.1])]

    def _picture_enabled(self) -> bool:
        return True

    def _take_picture(self, snapshot: Snapshot) -> Picture:
        encoded = "YWZ0ZXI=" if self.ex.lines else "YmVmb3Jl"
        return Picture(f"data:image/jpeg;base64,{encoded}", 1, 600, 400, 1.0)

    def _where(self, snapshot: Snapshot, cloud: bool, front: FrontContext | None = None) -> str:
        return ""

    def _read_front(self, heard: object) -> Snapshot:
        snapshot = super()._read_front(heard)
        snapshot.elements[0].kind = "canvas"
        return snapshot


class PicturePlanner(RecordingPlanner):
    def plan(self, language: str, transcript: str, snapshot: Snapshot, history: list[str],
             notes: list[str], picture: str | None = None) -> list[Action]:
        assert picture and snapshot.texts in ([], ["64"])
        return super().plan(language, transcript, snapshot, history)


@pytest.mark.parametrize("texts", [[], ["64"]])
def test_a_picture_turn_checks_canvas_numbers_locally_before_the_next_action(texts: list[str]) -> None:
    replay = CanvasReplay([texts], [])
    replay.brain = PicturePlanner(["key left\nkey down"])

    report = replay.handle("Play until there is a 128 tile", "en")

    assert report.finished and replay.ex.lines == ["key left"]
    assert report.pictures == 1


class ExpensivePlanner(RecordingPlanner):
    def plan(self, language: str, transcript: str, snapshot: Snapshot, history: list[str]) -> list[Action]:
        reply = super().plan(language, transcript, snapshot, history)
        self.last.cost_usd = 1.0
        return reply


def test_a_known_charge_for_the_current_turn_stops_its_first_action() -> None:
    replay = Replay([["Start"]], [])
    replay.brain = ExpensivePlanner(["press #1"])

    report = replay.handle("Try", "en")

    assert report.error and report.cost_usd == 1.0 and not replay.ex.lines


def test_chained_actions_cannot_exceed_the_long_task_step_limit() -> None:
    replay = Replay([["Start"], ["Next"], ["End"]], ["long\nkey right\nkey left"])
    replay.max_steps = 1

    report = replay.handle("Try", "en")

    assert report.error == STEP_LIMIT and replay.ex.lines == ["key right"]


def test_a_stop_during_local_goal_inspection_prevents_the_plan() -> None:
    class Interrupted(CanvasReplay):
        def recognize(self, image: bytes) -> list[tuple[str, list[float]]]:
            self.ex.stop.set()
            return []

    replay = Interrupted([[]], [])
    replay.brain = PicturePlanner(["key down"])
    report = replay.handle("Play until there is a 128", "en")

    assert report.stopped and not replay.brain.histories and not replay.ex.lines
