from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING

from ..judge.enums import QuestionKind
from ..judge.schema import Evidence, Question
from ..snapshot import Projection
from . import lines, settings
from .batches import BatchGuards, LineBatch

if TYPE_CHECKING:
    from .agent import LiveAgent

MINIMUM_YES_PROBABILITY = 0.5


def _act(agent: LiveAgent, arguments: Mapping[str, object]) -> str:
    raw_lines = lines.requested_lines(arguments)
    if not raw_lines:
        return settings.result("done" if raw_lines is not None else "failed")

    guards = BatchGuards(is_stopped=agent.is_stopped, is_guided=agent._deps.is_guided,
                         is_busy=agent._deps.task.is_running)
    outcome = LineBatch(agent._parse, lambda _raw, action: agent.run(action), guards).run(raw_lines)
    if outcome.executed == 0 and outcome.result == settings.result("done"):
        return settings.result("failed")

    return outcome.result


def _find(agent: LiveAgent, arguments: Mapping[str, object]) -> str:
    token = agent._find_fresh(str(arguments.get("target") or ""))
    if token is None:
        return settings.result("not_found")
    return token


def _check(agent: LiveAgent, arguments: Mapping[str, object]) -> str:
    question = str(arguments.get("question") or "")
    if not question:
        return settings.result("failed")
    snapshot = agent._fresh_screen()
    if agent.is_stopped():
        return settings.result("interrupted")
    evidence = Evidence(text=snapshot.render(Projection()))
    asked = Question(name="screen", kind=QuestionKind.PREDICATE, instructions=question)
    answers = agent._deps.judge.decide([asked], evidence, settings.judge_timeout_seconds())
    if not answers:
        return settings.result("failed")
    return settings.result("yes" if (answers[0].probability or 0.0) >= MINIMUM_YES_PROBABILITY else "no")


def _say(agent: LiveAgent, arguments: Mapping[str, object]) -> str:
    text = str(arguments.get("text") or "")
    if text:
        agent._deps.show(text)
    return settings.result("done")


def _mark(agent: LiveAgent, arguments: Mapping[str, object]) -> str:
    guards = BatchGuards(is_stopped=agent.is_stopped, is_guided=agent._deps.is_guided,
                         is_busy=agent._deps.task.is_running)
    batch = LineBatch(lambda raw: agent._parse(raw, lambda token: None), agent._perform_mark, guards)

    return batch.run(lines.requested_lines(arguments)).result


def _task(agent: LiveAgent, arguments: Mapping[str, object]) -> str:
    operation = str(arguments.get("operation") or "")
    if operation == "delegate":
        if agent.is_stopped():
            return settings.result("interrupted")
        if agent._deps.is_guided():
            return settings.result("failed")
        text = arguments.get("text")
        if not isinstance(text, str) or not text.strip():
            return settings.result("failed")
        return agent._deps.task.start(text.strip())
    if operation == "stop":
        return agent._deps.task.stop()
    if operation == "status":
        return agent._deps.task.status()
    return settings.result("failed")


TOOL_CALLS: dict[str, Callable[[LiveAgent, Mapping[str, object]], str]] = {
    "act": _act,
    "find": _find,
    "check": _check,
    "say": _say,
    "mark": _mark,
    "task": _task,
}
