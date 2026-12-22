import re
from dataclasses import dataclass
from functools import cache
from time import perf_counter_ns
from urllib.parse import quote_plus

from runtime import marks
from runtime.answerrequest import AnswerRequest
from runtime.snapshot import Snapshot
from runtime.fast import READY, Router, Step

from .catalog import LANGUAGES, _load, _mapping, _strings
from .desktop import fixtures, router


@dataclass(frozen=True)
class Request:
    id: str
    lang: str
    family: str
    command: str
    expected: str
    follow: int


@dataclass(frozen=True)
class Result:
    id: str
    lang: str
    family: str
    ok: bool
    failure: str
    expected: str
    actual: str
    follow: int
    expected_follow: int
    early_conflict: bool
    ms_done: float


def _expected(kind: str, target: str, language: str) -> str:
    if kind in fixtures()["search"]:
        address = fixtures()["search"][kind].replace("{language}", language)
        return f'open_url "{address}{quote_plus(target)}"'
    if kind == "website":
        return f'open_url "{fixtures()["sites"][target]}"'
    if kind == "openapp":
        return f'open_app "{target}"'
    if kind in ("press", "scroll", "math"):
        return f"{kind} {target}"
    if kind in ("question", "greeting", "erase"):
        return kind

    raise ValueError(f"unknown quick action {kind}")


@cache
def requests() -> tuple[Request, ...]:
    """Load paired commands with expected effects independent of the router output."""
    items = []
    for identifier, data in _load("quick").items():
        entry = _mapping(data)
        family = str(entry["kind"])
        for language in LANGUAGES:
            command, target = _strings(entry[language], 2)
            expected = _expected(family, target, language)
            items.append(Request(identifier, language, family, command, expected, int(family == "play")))

    return tuple(items)


def _line(step: Step) -> str:
    if step.control:
        return f"press {step.control.target.name.lower()}"
    if step.intent == "math" and len(step.recipe) == 1:
        match = re.search(r'(?<![\d.,-])(\d+)"$', step.recipe[0])
        if match:
            return "math " + match[1]

    return step.line or step.status


def _resolve(task: Request, rules: Router) -> tuple[str, int]:
    reply = marks.reply_line(task.command, task.lang)
    if reply:
        return ("greeting" if reply.startswith('note "') else reply), 0

    question = AnswerRequest(task.command, task.lang)
    if question.field_labels:
        profile = fixtures()[task.lang]
        answer = question.field_answer(Snapshot(app={}, texts=[profile["employer"]]), [])
        return ("question" if profile["answer"] in answer else "no-evidence"), 0

    steps = rules.parse(task.command, task.lang, final=True)
    if len(steps) != 1:
        return "multiple" if steps else "empty", 0

    return _line(steps[0]), steps[0].follow


def _conflict(task: Request, rules: Router,
              partial_steps: dict[tuple[str, str], list[Step]] | None = None) -> bool:
    words = task.command.split()
    partial = " ".join(words[:-1])
    if not partial:
        return False

    key = (task.lang, partial)
    steps = partial_steps.get(key) if partial_steps is not None else None
    if steps is None:
        steps = rules.parse(partial, task.lang, quiet_ms=500)
        if partial_steps is not None:
            partial_steps[key] = steps

    return any(step.status == READY and (_line(step), step.follow) != (task.expected, task.follow)
               for step in steps)


def check(task: Request, rules: Router,
          partial_steps: dict[tuple[str, str], list[Step]] | None = None) -> Result:
    """Measure one final decision and diagnose a conflicting decision one word earlier.

    Args:
        task: Request and expected outcome to check.
        rules: Router for the request language.
        partial_steps: Optional shared cache of partial parse results.

    Returns:
        The result with observed action, failure and timing.
    """
    start = perf_counter_ns()
    actual, follow = _resolve(task, rules)
    elapsed = (perf_counter_ns() - start) / 1_000_000
    failure = ""
    if actual != task.expected:
        failure = "unresolved" if actual in ("brain", "empty", "wait") else "wrong-action"
    elif follow != task.follow:
        failure = "wrong-playback"

    return Result(task.id, task.lang, task.family, not failure, failure, task.expected, actual, follow,
                  task.follow, _conflict(task, rules, partial_steps), elapsed)


def measure(selected: list[Request]) -> list[Result]:
    """Use one clean router per language for a batch of short requests."""
    routers: dict[str, Router] = {}
    partial_steps: dict[tuple[str, str], list[Step]] = {}
    results: list[Result] = []
    for task in selected:
        if task.lang not in routers:
            routers[task.lang] = router(task.lang)
        results.append(check(task, routers[task.lang], partial_steps))

    return results
