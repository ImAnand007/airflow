from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field

from runtime import longtask, ownplanner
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
