from __future__ import annotations

from runtime.actions import parse
from runtime.axtree import Snapshot
from runtime.executor import Result
from runtime.historyprivacy import PlannerHistory
from runtime.longtask import AutomaticTurns, Budget
from runtime.planner import BrainError, Call
from runtime.revision import Revision
from runtime.session_types import FrontContext, Report
from runtime.safety import StopFlag
from runtime.taskends import CLOSE, DEFAULT_UNFINISHED, Closing, closing_answer
from tests.support.longtask_fakes import BoardSession, Hands, Planner


class Closed:
    cloud = True
    sees_content = True

    def __init__(self, reply: str = 'answer "closed."', cost: float = 0.25, ms: float = 42.0,
                 fails: bool = False) -> None:
        self.reply, self.cost, self.ms, self.fails = reply, cost, ms, fails
        self.turns: list[dict[str, object]] = []
        self.last = Call(provider="fake", model="fake")

    def plan(self, lang, transcript, snap, history, notes=None):
        self.turns.append({"transcript": transcript, "history": list(history), "snap": snap})
        self.last = Call(provider="fake", model="fake", cost_usd=self.cost, ms_total=self.ms)
        if self.fails:
            raise BrainError("the stream failed")
        yield from parse(self.reply)


def closing(brain: Closed, report: Report | None = None, projection: PlannerHistory | None = None,
            is_private: bool = False, snapshot: Snapshot | None = None, budget: Budget | None = None,
            stop: StopFlag | None = None, revision: Revision | None = None, ticket: object = None,
            account=None) -> Closing:
    return Closing(brain=brain, report=report or Report(lang="en", transcript="do it", error="boom"),
                   projection=projection or PlannerHistory([], controls=False), is_private=is_private,
                   snapshot=snapshot, budget=budget or Budget(4, 4, long=True), stop=stop or StopFlag(),
                   revision=revision, ticket=ticket, account=account or (lambda report: None))


def test_a_task_that_ends_with_an_error_is_closed_with_the_planners_own_words() -> None:
    planner = Planner(["long\npress #1"] + ["press #1"] * 2 + ['answer "I stopped: nothing changed."'])
    session = BoardSession(planner)
    session.advancing = False

    report = session.handle("play a game", "en")

    assert report.error and report.answer == "I stopped: nothing changed."


def test_a_task_that_ends_with_an_error_falls_back_to_the_localized_reason() -> None:
    planner = Planner(["long\npress #1"] + ["press #1"] * 4)
    session = BoardSession(planner)
    session.advancing = False

    report = session.handle("play a game", "en")

    assert report.error and report.answer == DEFAULT_UNFINISHED


def test_the_localized_reason_uses_the_language_of_the_request() -> None:
    planner = Planner(["long\npress #1"] + ["press #1"] * 4)
    session = BoardSession(planner)
    session.advancing = False

    report = session.handle("jugá un juego", "es")

    assert report.answer == "No pude terminar la tarea."


def test_action_lines_in_the_closing_reply_are_not_run() -> None:
    planner = Planner(["long\npress #1"] + ["press #1"] * 3 + ["press #2"])
    session = BoardSession(planner)
    session.advancing = False

    report = session.handle("play a game", "en")

    assert report.answer == DEFAULT_UNFINISHED
    assert session.ex.ran == ["press #1"] * 3


def test_a_task_that_already_told_the_user_something_is_not_closed_again() -> None:
    planner = Planner(['long\nanswer "There is nothing to do."', "press #1"] + ["press #1"] * 4)
    session = BoardSession(planner)
    session.advancing = False

    report = session.handle("play a game", "en")

    assert report.answer == "There is nothing to do."


def test_the_closing_request_is_asked_with_the_projected_history() -> None:
    brain = Closed()
    projection = PlannerHistory(['type #4 "the secret words"   -> done', "press #1"], controls=True)

    closing_answer(closing(brain, projection=projection))

    history = brain.turns[0]["history"]
    assert "type #4" in history and not any("secret words" in line for line in history)


def test_the_closing_view_keeps_what_a_private_turn_withheld() -> None:
    history = ["press #1"]
    projection = PlannerHistory(history, controls=False)
    projection.append_result('type #3 "the secret words"', None)
    projection.view(private=True)
    projection.append_result("press #2", None)
    brain = Closed()

    closing_answer(closing(brain, projection=projection))

    assert brain.turns[0]["history"] == ["press #2"]


def test_the_closing_instruction_is_part_of_the_command_and_not_of_the_history() -> None:
    brain = Closed()

    closing_answer(closing(brain))

    assert CLOSE in str(brain.turns[0]["transcript"])
    assert all(CLOSE not in line for line in brain.turns[0]["history"])


def test_a_task_stopped_before_the_closing_request_is_not_asked_again() -> None:
    brain, stop = Closed(), StopFlag()
    stop.set()
    report = Report(lang="en", transcript="do it", error="boom")

    closing_answer(closing(brain, report, stop=stop))

    assert brain.turns == [] and report.answer == DEFAULT_UNFINISHED


def test_a_superseded_request_is_not_asked_for_a_closing_answer() -> None:
    brain, revision = Closed(), Revision()
    ticket = revision.ticket()
    revision.change()
    report = Report(lang="en", transcript="do it", error="boom")

    closing_answer(closing(brain, report, revision=revision, ticket=ticket))

    assert brain.turns == [] and report.answer == DEFAULT_UNFINISHED


def test_a_task_out_of_budget_is_not_asked_for_a_closing_answer() -> None:
    brain = Closed()
    report = Report(lang="en", transcript="do it", error="boom", ms_total=5_000.0)
    budget = Budget(4, 4, long=True, limits={"longest_s": 1.0, "most_usd": 1.0})

    closing_answer(closing(brain, report, budget=budget))

    assert brain.turns == [] and report.answer == DEFAULT_UNFINISHED


def test_a_task_that_used_its_turns_is_not_asked_for_a_closing_answer() -> None:
    brain = Closed()
    report = Report(lang="en", transcript="do it", error="boom")
    budget = Budget(2, 2, long=True)
    budget.planner_turn = 2

    closing_answer(closing(brain, report, budget=budget))

    assert brain.turns == [] and report.answer == DEFAULT_UNFINISHED


def test_a_closing_call_is_recorded_in_the_report_like_any_other_planner_call() -> None:
    brain = Closed()
    report = Report(lang="en", transcript="do it", error="boom", ms_total=100.0)
    asked: list[Report] = []

    closing_answer(closing(brain, report, account=asked.append))

    assert asked == [report] and report.ms_total == 142.0


def test_a_closing_call_that_fails_after_reporting_usage_is_still_counted() -> None:
    brain = Closed(fails=True)
    report = Report(lang="en", transcript="do it", error="boom", ms_total=100.0)
    asked: list[Report] = []

    closing_answer(closing(brain, report, account=asked.append))

    assert report.answer == DEFAULT_UNFINISHED and asked == [report] and report.ms_total == 142.0


def test_the_closing_call_counts_in_the_reports_calls_and_cost() -> None:
    planner = Planner(["long\npress #1"] + ["press #1"] * 2 + ['answer "closed."'], cost=0.05)
    session = BoardSession(planner)
    session.advancing = False

    report = session.handle("play a game", "en")

    assert report.answer == "closed."
    assert report.cloud_calls == len(planner.turns)
    assert report.cost_usd == round(0.05 * len(planner.turns), 6)


class Breaking(Planner):
    break_at = 3

    def plan(self, lang, transcript, snap, history, notes=None, picture=None, system=None):
        if len(self.turns) >= self.break_at:
            self.turns.append({"transcript": transcript, "history": list(history), "snap": snap})
            self.last = Call(provider="fake", model="fake", cost_usd=self.cost, ms_total=5.0)
            raise BrainError("the stream failed")
        yield from super().plan(lang, transcript, snap, history, notes, picture, system)


def test_a_closing_call_that_fails_still_counts_its_cost() -> None:
    planner = Breaking(["long\npress #1"] + ["press #1"] * 3, cost=0.05)
    session = BoardSession(planner)
    session.advancing = False

    report = session.handle("play a game", "en")

    assert report.answer == DEFAULT_UNFINISHED
    assert report.cloud_calls == len(planner.turns)
    assert report.cost_usd == round(0.05 * len(planner.turns), 6)


class Failing(Hands):
    def run(self, action, snap, lang, wait=True):
        self.ran.append(action.line())
        return Result("failed", action.line(), detail="the file secret.txt is not on the screen")


def test_a_controls_only_closing_request_is_told_no_results() -> None:
    planner = Planner(["long\npress #1"] + ["press #1"] * 2 + ['answer "closed."'])
    planner.sees_content = False
    session = BoardSession(planner)
    session.advancing = False
    session.ex = Failing()

    report = session.handle("play a game", "en")

    assert report.answer == "closed."
    assert all("secret.txt" not in line for line in planner.turns[-1]["history"])


class PrivateSession(BoardSession):
    def _front_context(self, bundle_id: str | None, cloud: bool) -> FrontContext:
        return FrontContext(None, True)


def test_a_private_window_closes_without_its_screen_or_its_withheld_lines() -> None:
    planner = Planner(["long\npress #1"] + ["press #1"] * 2 + ['answer "closed."'])
    session = PrivateSession(planner)
    session.advancing = False

    report = session.handle("play a game", "en")

    closed = planner.turns[-1]
    assert report.answer == "closed."
    assert closed["snap"].elements == [] and closed["snap"].texts == []
    assert all("press #1" not in line for line in closed["history"])


class BusyReader:
    def __init__(self) -> None:
        self.pumped: list[float] = []

    def pump(self, seconds: float) -> None:
        self.pumped.append(seconds)

    def front(self) -> dict[str, object]:
        return {"name": "Other", "bundle_id": "com.example.other", "pid": 99}

    def window(self, pid: int, limits: object) -> tuple[dict, dict]:
        return {"title": "A private note"}, {"error": "cannot complete"}

    def menu_tree(self, pid: int, limits: object) -> tuple[dict, dict]:
        return {}, {}


class BusySession(BoardSession):
    def __init__(self, brain: Planner) -> None:
        super().__init__(brain)
        self.reader = BusyReader()

    def _read_front(self, heard: object) -> Snapshot:
        shown = super()._read_front(heard)
        shown.stats = {"window": {"error": "cannot complete"}}
        return shown


def test_a_closing_request_gets_no_screen_when_no_planning_turn_was_given_one() -> None:
    planner = Planner(['answer "closed."'])
    session = BusySession(planner)

    session.handle("play a game", "en", max_rounds=AutomaticTurns(2))

    assert planner.turns[-1]["snap"] is None
