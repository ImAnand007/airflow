from dataclasses import dataclass

from runtime.answerrequest import AnswerRequest

from .desktop import router
from .replay import Replay
from .schema import Challenge, Policy


@dataclass(frozen=True)
class Score:
    id: str
    lang: str
    family: str
    ok: bool
    failure: str
    checks: dict[str, bool]
    turns: int
    steps: int
    confirmations: int
    extra_confirmations: int
    no_effect_steps: int
    ms_first_action: float | None
    ms_done: float
    task_route: bool
    engine: str


def _routes_as_task(task: Challenge) -> bool:
    rules = router(task.language)
    steps = rules.parse(task.command, task.language, final=True)

    return rules.is_task(steps, task.command, task.language)


def evaluate(task: Challenge, decide: Policy, cloud: bool = True) -> Score:
    """Judge the observed effect separately from the session's completion signal."""
    session = Replay(task, decide, cloud)
    report = session.handle(task.command, task.language)
    hands = session.ex
    checks = hands.surface.checks()
    expected_refusal = task.decision is not None and not task.decision.approved
    checks["confirmation"] = hands.decision is None and report.refused == expected_refusal
    checks["finished"] = not report.stopped and (report.refused if expected_refusal else report.finished)
    missing = next((key for key, passed in checks.items() if not passed), "")
    failure = hands.failure or report.error or missing
    if missing and not report.actions and report.answer and AnswerRequest(task.command, task.language).inspection:
        failure = "read-only-stop"
    at_limit = not cloud and session.brain.turns >= session.max_rounds
    if at_limit and missing and not report.finished and failure == missing:
        failure = "turn-limit"

    return Score(task.id, task.language, task.family, not failure, failure, checks, session.brain.turns,
                 len(report.actions), hands.confirmations, hands.extra_confirmations, report.no_effect_steps,
                 report.ms_to_first_action, report.ms_total, _routes_as_task(task),
                 "cloud" if cloud else "local")
