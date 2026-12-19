from __future__ import annotations

import threading
import time
from dataclasses import dataclass

from benchmark.background.acceptance import accept
from benchmark.background.schema import AppSighting, BackgroundAgent, BackgroundHost, Verdict, Watched
from benchmark.background.spec import BackgroundSpec, is_declared_target
from benchmark.tasks import Task, TaskResult, _agent_call, _evaluate, _expand, _set_stage, _Timeout
from runtime import target as command_target


class StageFailed(Exception):
    pass


@dataclass(frozen=True)
class BackgroundResult:
    result: TaskResult
    needs_front: bool
    checks_ok: bool
    witness_ok: bool
    witness_reason: str
    typed_into_user_app: int
    verdict: Verdict | None


@dataclass(frozen=True)
class _Call:
    task: Task
    lang: str
    request: str
    target: AppSighting


@dataclass
class _Outcome:
    agent_answer: dict
    checks: tuple[bool, str] = (False, "")
    witness: tuple[bool, str] = (False, "")
    verdict: Verdict | None = None
    typed_into_user_app: int = 0
    failure: str = ""


def run_background_task(task: Task, lang: str, agent: BackgroundAgent, host: BackgroundHost) -> BackgroundResult:
    """Run one task while the user's app stays in front, and judge it with the witness.

    The task passes only when its checks hold, the witness saw no change the user did not make
    (or, for a task that needs the front, exactly one bring-forward after which the user's app was
    back), and nothing the agent typed reached the user's window. The host is always tidied.
    """
    started = time.monotonic()
    outcome = _Outcome(agent_answer={})
    try:
        _run(task, lang, (agent, host), outcome)
    except _Timeout:
        outcome.failure = "timeout"
    except Exception as error:  # noqa: BLE001  a broken task never stops the run
        outcome.failure = f"{type(error).__name__}: {error}"
    finally:
        host.tidy()

    return _result(task, lang, outcome, time.monotonic() - started)


def _run(task: Task, lang: str, seams: tuple[BackgroundAgent, BackgroundHost], outcome: _Outcome) -> None:
    agent, host = seams
    spec = task.background
    opening = host.state()
    command_target.clear()            # the window the task before worked in is not this stage's: it opens in front
    _set_stage(task, host, opening)
    target = _staged_target(spec, host)
    call = _Call(task, lang, _expand(task.say[lang], opening), target)

    agent.begin()
    user = host.show_user_app()
    if user is None:
        raise StageFailed("the user's app did not come to the front")
    settles = getattr(host, "stays_in_front", None)
    if settles is not None and not settles(user):
        # An app the stage has just launched can still take the front a moment later: that would
        # be read as the agent's doing.
        raise StageFailed("the user's app did not stay in front before the request")

    witness = host.watch(Watched(user.pid, target.pid))
    witness.start()
    try:
        outcome.agent_answer = _call_while_watched(call, agent, host)
    finally:
        outcome.verdict = witness.stop()
        outcome.witness = accept(outcome.verdict, spec.needs_front)

    outcome.typed_into_user_app = len(host.text_typed_in_user_app())
    outcome.checks = _check(task, host.state_of(target), opening, outcome.agent_answer)


def _staged_target(spec: BackgroundSpec, host: BackgroundHost) -> AppSighting:
    front = host.front_app()
    if front is None or not is_declared_target(spec, front.bundle_id, host.browsers()):
        found = front.describe() if front is not None else "no app"
        raise StageFailed(f"the stage left {found} in front, not the target {spec.target}")
    return front


def _call_while_watched(call: _Call, agent: BackgroundAgent, host: BackgroundHost) -> dict:
    closer = _closer(call.task.background, host, call.target)
    try:
        answer = _agent_call(agent, call.request, call.lang, call.task.max_seconds, host)
    finally:
        if closer is not None:
            closer.cancel()

    host.wait_for_late_effects()
    return answer


def _closer(spec: BackgroundSpec, host: BackgroundHost, target: AppSighting) -> threading.Timer | None:
    if spec.close_target_after_seconds is None:
        return None

    closer = threading.Timer(spec.close_target_after_seconds, host.close_target_window, args=(target,))
    closer.daemon = True
    closer.start()
    return closer


def _check(task: Task, state: dict, opening: dict, answer: dict) -> tuple[bool, str]:
    if answer.get("error"):
        return False, str(answer["error"])

    stopped_because = str(answer.get("stopped_because") or "")
    declares_stop = any(name == "stopped_because" for name, _ in task.expect)
    if stopped_because and not declares_stop:
        return False, f"the command stopped: {stopped_because}"

    judged = dict(state)
    judged.setdefault("sandbox", opening.get("sandbox") or "")
    judged.update(answer=str(answer.get("answer") or ""), steps=int(answer.get("steps") or 0),
                  stopped_because=stopped_because)
    return _evaluate(task.expect, judged)


def _result(task: Task, lang: str, outcome: _Outcome, elapsed_in_seconds: float) -> BackgroundResult:
    checks_ok, checks_reason = outcome.checks
    accepted, witness_reason = outcome.witness
    typed = outcome.typed_into_user_app
    if typed:
        witness_reason = "; ".join(filter(None, [witness_reason, f"{typed} character(s) reached the user's window"]))
    witness_ok = accepted and not typed

    ok = checks_ok and witness_ok and not outcome.failure
    reason = "" if ok else "; ".join(filter(None, [outcome.failure, checks_reason, witness_reason]))
    answer = outcome.agent_answer
    seconds = float(answer.get("seconds") or 0.0) or round(elapsed_in_seconds, 2)
    result = TaskResult(task.id, lang, ok, seconds, int(answer.get("steps") or 0), int(answer.get("cloud_calls") or 0),
                        float(answer.get("cost_usd") or 0.0), reason, task.tags)
    return BackgroundResult(result, task.background.needs_front, checks_ok, witness_ok, witness_reason, typed,
                            outcome.verdict)
