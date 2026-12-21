from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field

from runtime import longtask, ownplanner
from runtime.fast import BRAIN, READY, Step as FastStep
from runtime.routing import activity_message


@dataclass
class Step:
    intent: str
    text: str
    is_private: bool = False


@dataclass
class Brain:
    cloud: bool


@dataclass
class Session:
    brain: Brain
    calls: list[dict] = field(default_factory=list)

    def handle(self, text: str, lang: str, started: float, **given: object) -> str:
        self.calls.append({"text": text, "lang": lang, **given})
        return "report"


@dataclass
class Executor:
    dry_run: bool = False


class Holding:
    @contextmanager
    def held(self):
        yield


@dataclass
class Live:
    session: Session
    ex: Executor = field(default_factory=Executor)
    private: bool = False
    long_running: Holding = field(default_factory=Holding)
    brain_reports: list[object] = field(default_factory=list)

    def _private_front(self) -> bool:
        return self.private


def test_a_task_runs_on_the_sessions_own_cloud_planner_with_automatic_turns() -> None:
    live = Live(Session(Brain(cloud=True)))

    halted = ownplanner.run_or_refuse(live, Step("task", "jugá al ajedrez"), "es", 1.0, ["open_app"])

    assert halted == ""
    assert live.brain_reports == ["report"]
    assert live.session.calls[0]["history"] == ["open_app"]
    assert isinstance(live.session.calls[0]["max_rounds"], longtask.AutomaticTurns)


def test_an_activity_without_any_cloud_planner_says_it_needs_one() -> None:
    live = Live(Session(Brain(cloud=False)))

    halted = ownplanner.run_or_refuse(live, Step("task", "jugá al ajedrez"), "es", 1.0, [])

    assert halted == activity_message("es")
    assert not live.session.calls


def test_a_private_or_dry_run_task_is_never_sent_to_the_planner() -> None:
    private = Live(Session(Brain(cloud=True)), private=True)
    dry = Live(Session(Brain(cloud=True)), ex=Executor(dry_run=True))
    marked = Live(Session(Brain(cloud=True)))

    assert ownplanner.run_or_refuse(private, Step("task", "organize these files"), "en", 1.0, [])
    assert ownplanner.run_or_refuse(dry, Step("task", "organize these files"), "en", 1.0, [])
    assert ownplanner.run_or_refuse(marked, Step("task", "organize these files", is_private=True), "en", 1.0, [])
    assert not private.session.calls and not dry.session.calls and not marked.session.calls


def test_a_goal_that_is_not_a_task_keeps_the_plain_reason() -> None:
    live = Live(Session(Brain(cloud=True)))

    assert ownplanner.run_or_refuse(live, Step("goal", "scroll to the end"), "en", 1.0, []) == ownplanner.NEEDS_PLANNER


def test_the_clauses_left_after_one_ran_become_one_task() -> None:
    steps = [FastStep(0, "other", BRAIN, None, "do the first thing"),
             FastStep(1, "other", BRAIN, None, "do the second thing")]

    planned = ownplanner.as_one_task(steps, {0: "@brain"}, "do the first thing and then the second")

    assert [step.intent for step in planned] == ["task"]
    assert planned[0].index == 1
    assert planned[0].text == "do the first thing and then the second"


def test_the_ready_clauses_before_the_task_stay_ready() -> None:
    steps = [FastStep(0, "open", READY, 'open_app "Chess"', "open Chess"),
             FastStep(1, "other", BRAIN, None, "do the first thing"),
             FastStep(2, "other", BRAIN, None, "do the second thing")]

    planned = ownplanner.as_one_task(steps, {1: "@brain"}, "open Chess and do the two things")

    assert [step.intent for step in planned] == ["open", "task"]
    assert planned[0].line == 'open_app "Chess"' and planned[1].index == 2


def test_without_a_fired_clause_the_open_clause_names_the_task() -> None:
    steps = [FastStep(0, "open", READY, 'open_app "Chess"', "open Chess"),
             FastStep(1, "task", BRAIN, None, "play a game")]

    planned = ownplanner.as_one_task(steps, {}, "open Chess and play a game")

    assert [step.intent for step in planned] == ["open", "task"]
    assert planned[1].index == 1 and planned[1].text == "play a game"


def test_a_task_whose_open_clauses_all_ran_is_left_as_it_was() -> None:
    steps = [FastStep(0, "other", BRAIN, None, "do the first thing")]

    planned = ownplanner.as_one_task(steps, {0: "@brain"}, "do the first thing")

    assert planned is steps
