"""Task mode's benchmark: a multi-step request, checked from the Mac's state when it ends.

`data/eval/agent_tasks.yaml` describes each task: the request in every language, the starting
lines, the checks, a time limit, tags and an optional `follow`. `run_task` sets the stage, asks
the agent and evaluates the checks over one snapshot of the Mac. Nothing here drives the real Mac.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import re
import threading
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from urllib.parse import urlsplit

import numpy as np
import yaml

from benchmark import seen
from benchmark.background.spec import BackgroundSpec, parse_background
from benchmark.comparison_capture import count_no_effect_steps, format_cost, total_if_complete
from runtime import lang as L
from runtime import target as command_target

ROOT = L.ROOT
OUT = os.path.join(ROOT, "benchmark", "out")
TASKS_PATH = os.path.join(ROOT, "data", "eval", "agent_tasks.yaml")
LANGS = ("es", "en")

State = dict
Verdict = tuple[bool, str]
Check = Callable[[State, object], Verdict]

# App names a check may use for front_app, next to the macOS bundle identifiers themselves.
_APP_ALIASES = {
    "finder": "com.apple.finder",
    "safari": "com.apple.safari",
    "google chrome": "com.google.chrome",
    "textedit": "com.apple.textedit",
    "calculator": "com.apple.calculator",
    "calendar": "com.apple.ical",
    "clock": "com.apple.clock",
    "system settings": "com.apple.systempreferences",
    "settings": "com.apple.systempreferences",
    "notes": "com.apple.notes",
    "terminal": "com.apple.terminal",
    "preview": "com.apple.preview",
    "photos": "com.apple.photos",
}


# --- the checks, each a pure function of one snapshot --------------------------------------


_MARKS = dict.fromkeys(map(ord, "\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069\ufeff"))


def _fold(value: object) -> str:
    """Folded for comparison, without the invisible direction marks some apps write between characters."""
    return L.fold(str(value if value is not None else "").translate(_MARKS))


def _screen(state: State) -> str:
    labels = state.get("labels") or []
    if isinstance(labels, str):
        return labels
    return " | ".join(str(x) for x in labels)


def _app_candidates(want: object) -> set[str]:
    """The folded forms an app may appear as: the name itself, its bundle id, and vice versa."""
    w = _fold(want)
    out = {w}
    if w in _APP_ALIASES:
        out.add(_APP_ALIASES[w])
    out |= {name for name, bundle in _APP_ALIASES.items() if bundle == w}
    return out


def check_url_contains(state: State, arg: object) -> Verdict:
    url = str(state.get("url") or "")
    if _fold(arg) in _fold(url):
        return True, ""
    return False, f"the page is {url[:80]!r}, it does not contain {arg!r}"


def check_url_matches(state: State, arg: object) -> Verdict:
    url = str(state.get("url") or "")
    if re.search(str(arg), url, re.IGNORECASE):
        return True, ""
    return False, f"the page is {url[:80]!r}, it does not match {arg!r}"


def check_title_contains(state: State, arg: object) -> Verdict:
    title = str(state.get("title") or "")
    if _fold(arg) in _fold(title):
        return True, ""
    return False, f"the window is {title!r}, it does not contain {arg!r}"


def check_front_app(state: State, arg: object) -> Verdict:
    front = _fold(state.get("front_app"))
    wants = arg if isinstance(arg, (list, tuple)) else [arg]
    for want in wants:
        if any(c and c in front for c in _app_candidates(want)):
            return True, ""
    return False, f"the front app is {state.get('front_app')!r}, not {arg!r}"


def check_text_on_screen(state: State, arg: object) -> Verdict:
    if _fold(arg) in _fold(_screen(state)):
        return True, ""
    return False, f"{arg!r} is not on screen"


def check_text_not_on_screen(state: State, arg: object) -> Verdict:
    if _fold(arg) in _fold(_screen(state)):
        return False, f"{arg!r} is still on screen"
    return True, ""


def check_page_text_contains(state: State, arg: object) -> Verdict:
    if _fold(arg) in _fold(state.get("page_text")):
        return True, ""
    return False, f"the page text does not contain {arg!r}"


def check_clipboard_contains(state: State, arg: object) -> Verdict:
    if _fold(arg) in _fold(state.get("clipboard")):
        return True, ""
    return False, f"the clipboard does not contain {arg!r}"


def check_file_contains(state: State, arg: object) -> Verdict:
    path = _expand(str(arg["path"]), state)
    text = str(arg["text"])
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            body = f.read()
    except OSError as e:
        return False, f"cannot read {path}: {e.strerror or e}"
    if _fold(text) in _fold(body):
        return True, ""
    return False, f"{path} does not contain {text!r}"


def check_file_matches(state: State, arg: object) -> Verdict:
    """A regular expression found in the file as it is on disk (the marks of an RTF included)."""
    path = _expand(str(arg["path"]), state)
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            body = f.read()
    except OSError as e:
        return False, f"cannot read {path}: {e.strerror or e}"
    if re.search(str(arg["regex"]), body):
        return True, ""
    return False, f"{path} does not match {arg['regex']!r}"


def check_file_exists(state: State, arg: object) -> Verdict:
    path = _expand(str(arg), state)
    if os.path.exists(path):
        return True, ""
    return False, f"{path} does not exist"


def check_answer_contains(state: State, arg: object) -> Verdict:
    answer = str(state.get("answer") or "")
    if _fold(arg) in _fold(answer):
        return True, ""
    return False, f"the answer {answer!r} does not contain {arg!r}"


def check_answer_matches(state: State, arg: object) -> Verdict:
    answer = str(state.get("answer") or "")
    if re.search(str(arg), answer, re.IGNORECASE):
        return True, ""
    return False, f"the answer {answer!r} does not match {arg!r}"


def check_steps_at_most(state: State, arg: object) -> Verdict:
    steps = int(state.get("steps") or 0)
    if steps <= int(arg):
        return True, ""
    return False, f"it took {steps} steps, more than {arg}"


def check_stopped_because(state: State, arg: object) -> Verdict:
    """The command stopped by itself, saying this reason (a background task whose window closed)."""
    stopped_because = str(state.get("stopped_because") or "")
    if stopped_because and _fold(arg) in _fold(stopped_because):
        return True, ""
    return False, f"the command did not stop because {arg!r} (it said {stopped_because!r})"


def check_action_matches(state: State, arg: object) -> Verdict:
    """A line the agent carried out matches this regex: what no snapshot shows, such as a drawing on a canvas."""
    lines = state.get("done_lines") or []
    if any(re.search(str(arg), str(line), re.IGNORECASE) for line in lines):
        return True, ""
    return False, f"no line the agent carried out matches {arg!r}"


def check_seen_text(state: State, arg: object) -> Verdict:
    """The text visible in the front window, read from its pixels: what it says and where it sits."""
    return seen.evaluate(list(state.get("seen_text") or []), arg)


def check_any_of(state: State, arg: object) -> Verdict:
    reasons = []
    for name, inner in arg:                                # validated as (name, arg) pairs by load
        ok, why = CHECKS[name](state, inner)
        if ok:
            return True, ""
        reasons.append(f"{name}: {why}")
    return False, "none of " + ("; ".join(reasons) or "the alternatives")


CHECKS: dict[str, Check] = {
    "url_contains": check_url_contains, "url_matches": check_url_matches, "title_contains": check_title_contains,
    "front_app": check_front_app, "text_on_screen": check_text_on_screen, "text_not_on_screen": check_text_not_on_screen,
    "page_text_contains": check_page_text_contains, "clipboard_contains": check_clipboard_contains,
    "file_contains": check_file_contains, "file_matches": check_file_matches, "file_exists": check_file_exists,
    "answer_contains": check_answer_contains, "answer_matches": check_answer_matches, "steps_at_most": check_steps_at_most,
    "stopped_because": check_stopped_because, "action_matches": check_action_matches, "seen_text": check_seen_text,
    "any_of": check_any_of,
}

_STR_CHECKS = ("url_contains", "url_matches", "title_contains", "text_on_screen", "text_not_on_screen",
               "page_text_contains", "clipboard_contains", "answer_contains", "answer_matches", "stopped_because",
               "action_matches")

_SEEN_LISTS = ("has", "lacks")
_SEEN_PAIRS = ("below", "right_of")


def _expand(text: str, state: State) -> str:
    """`{sandbox}` -> the scratch folder the host made for this run."""
    return text.replace("{sandbox}", str(state.get("sandbox") or ""))


# --- the task file -------------------------------------------------------------------------


@dataclass(frozen=True)
class Task:
    id: str
    say: dict[str, str]              # language code -> the request the agent hears
    start: tuple[str, ...]           # action lines that set the stage before the request
    expect: tuple[tuple[str, object], ...]   # every check must hold, in this order
    max_seconds: float
    tags: tuple[str, ...]
    follow: dict[str, str] = field(default_factory=dict)  # a second request, said after the first one ends
    files: tuple[tuple[str, str], ...] = ()   # (path with {sandbox}, content): files that exist before the stage is set
    background: BackgroundSpec | None = None  # run while the user's app stays in front (benchmark/background/)
    says_yes: tuple[str, ...] = ()            # the kinds of question this task's user answers yes to (the rest: no)


def _valid_seen_text(arg: object, tid: str) -> dict:
    """One seen_text mapping: has and lacks take texts, below and right_of take a pair of them."""
    if not isinstance(arg, dict) or not arg:
        raise ValueError(f"task {tid!r}: seen_text takes has, lacks, below or right_of, got {arg!r}")
    unknown = set(arg) - set(_SEEN_LISTS) - set(_SEEN_PAIRS)
    if unknown:
        raise ValueError(f"task {tid!r}: seen_text does not know {sorted(unknown)!r}")
    for name in _SEEN_LISTS:
        if name in arg and not (isinstance(arg[name], list) and all(isinstance(t, str) for t in arg[name])):
            raise ValueError(f"task {tid!r}: seen_text {name} takes a list of texts, got {arg[name]!r}")
    for name in _SEEN_PAIRS:
        if name in arg and not (isinstance(arg[name], list) and len(arg[name]) == 2
                                and all(isinstance(t, str) for t in arg[name])):
            raise ValueError(f"task {tid!r}: seen_text {name} takes two texts, got {arg[name]!r}")
    return arg


def _valid_check(check: object, tid: str) -> tuple[str, object]:
    """One check written as {name: arg} -> (name, arg), refusing what the runner cannot read."""
    if not isinstance(check, dict) or len(check) != 1:
        raise ValueError(f"task {tid!r}: every check is a single {{name: arg}} mapping, got {check!r}")
    name, arg = next(iter(check.items()))
    if name not in CHECKS:
        raise ValueError(f"task {tid!r}: unknown check {name!r}")
    if name in _STR_CHECKS and not isinstance(arg, str):
        raise ValueError(f"task {tid!r}: {name} takes a string, got {arg!r}")
    if name in ("url_matches", "answer_matches", "action_matches"):
        try:
            re.compile(arg)
        except re.error as e:
            raise ValueError(f"task {tid!r}: {name} has a bad regex {arg!r}: {e}") from e
    if name == "file_matches":
        if not isinstance(arg, dict) or "path" not in arg or "regex" not in arg:
            raise ValueError(f"task {tid!r}: file_matches needs a path and a regex, got {arg!r}")
        try:
            re.compile(str(arg["regex"]))
        except re.error as e:
            raise ValueError(f"task {tid!r}: file_matches has a bad regex {arg['regex']!r}: {e}") from e
    if name == "file_contains" and (not isinstance(arg, dict) or "path" not in arg or "text" not in arg):
        raise ValueError(f"task {tid!r}: file_contains needs a path and a text, got {arg!r}")
    if name == "front_app" and not isinstance(arg, (str, list, tuple)):
        raise ValueError(f"task {tid!r}: front_app takes a name, a bundle id or a list, got {arg!r}")
    if name == "steps_at_most" and (isinstance(arg, bool) or not isinstance(arg, (int, float))):
        raise ValueError(f"task {tid!r}: steps_at_most takes a number, got {arg!r}")
    if name == "seen_text":
        arg = _valid_seen_text(arg, tid)
    if name == "any_of":
        if not isinstance(arg, list) or not arg:
            raise ValueError(f"task {tid!r}: any_of needs a non-empty list of checks")
        arg = tuple(_valid_check(inner, tid) for inner in arg)
    return name, arg


def _valid_task(item: object, path: str, index: int) -> Task:
    if not isinstance(item, dict):
        raise ValueError(f"{path}: task #{index + 1} is not a mapping")
    tid = item.get("id")
    if not isinstance(tid, str) or not tid.strip():
        raise ValueError(f"{path}: task #{index + 1} has no id")
    say = item.get("say")
    if not isinstance(say, dict):
        raise ValueError(f"task {tid!r}: missing a say mapping")
    missing = [code for code in LANGS if not str(say.get(code) or "").strip()]
    if missing:
        raise ValueError(f"task {tid!r}: missing the request in {', '.join(missing)}")
    max_seconds = item.get("max_seconds")
    if isinstance(max_seconds, bool) or not isinstance(max_seconds, (int, float)) or max_seconds <= 0:
        raise ValueError(f"task {tid!r}: max_seconds must be a positive number")
    start = item.get("start") or []
    if not isinstance(start, list) or not all(isinstance(line, str) for line in start):
        raise ValueError(f"task {tid!r}: start must be a list of action lines")
    expect = item.get("expect")
    if not isinstance(expect, list) or not expect:
        raise ValueError(f"task {tid!r}: expect must be a non-empty list of checks")
    tags = item.get("tags") or []
    if not isinstance(tags, list) or not all(isinstance(tag, str) for tag in tags):
        raise ValueError(f"task {tid!r}: tags must be a list of strings")
    follow = item.get("follow") or {}
    if not isinstance(follow, dict) or (follow and any(not str(follow.get(code) or "").strip() for code in LANGS)):
        raise ValueError(f"task {tid!r}: follow must give the request in {', '.join(LANGS)}")
    checks = tuple(_valid_check(check, tid) for check in expect)
    files = item.get("files") or {}
    if not isinstance(files, dict) or not all(isinstance(k, str) and "{sandbox}" in k for k in files):
        raise ValueError(f"task {tid!r}: files must map paths inside {{sandbox}} to their content")
    says_yes = item.get("user_says_yes") or []
    if not isinstance(says_yes, list) or not all(isinstance(kind, str) for kind in says_yes):
        raise ValueError(f"task {tid!r}: user_says_yes must be a list of kinds of question")
    return Task(id=tid, say={code: str(say[code]) for code in LANGS}, start=tuple(start),
                expect=checks, max_seconds=float(max_seconds), tags=tuple(tags),
                follow={code: str(follow[code]) for code in LANGS} if follow else {},
                files=tuple((k, str(v)) for k, v in files.items()),
                background=parse_background(item.get("background"), tid), says_yes=tuple(says_yes))


class TaskUser:
    """The user of the task being run, asked before anything that sends, deletes, pays, types a
    password or runs in a terminal: no, except for the kinds the task says its user answers yes to."""

    def __init__(self) -> None:
        self.says_yes: set[str] = set()

    def ask(self, question, risk, lang_code) -> bool:
        return str(getattr(risk, "kind", risk)) in self.says_yes


USER = TaskUser()


def load(path: str = TASKS_PATH) -> list[Task]:
    """Read and validate the task file. Anything wrong names the task it is wrong in."""
    with open(path, encoding="utf-8") as f:
        raw = yaml.safe_load(f) or []
    if not isinstance(raw, list):
        raise ValueError(f"{path}: the task file must be a list of tasks")
    tasks, seen = [], set()
    for index, item in enumerate(raw):
        task = _valid_task(item, path, index)
        if task.id in seen:
            raise ValueError(f"{path}: the id {task.id!r} is used twice")
        seen.add(task.id)
        tasks.append(task)
    return tasks


# --- the runner ----------------------------------------------------------------------------


@dataclass(frozen=True)
class TaskResult:
    id: str
    lang: str
    ok: bool
    seconds: float | None
    steps: int
    cloud_calls: int
    cost_usd: float | None
    reason: str
    tags: tuple[str, ...]
    setup_seconds: float | None = None      # the stage itself, kept apart from the outcome time
    confirmations: int | None = None        # actions the confirmation gate had to approve
    false_activations: int | None = None    # actions fired on words the final transcript did not confirm
    setup_failed: int | None = None
    ms_first_action: float | None = None
    ms_done: float | None = None
    no_effect_steps: int | None = None


class _Timeout(Exception):
    """The agent did not return within the task's max_seconds."""


def _agent_call(agent: Callable[[str, str], dict], request: str, lang: str, max_seconds: float,
                host: object) -> dict:
    """Run the agent in a daemon thread for at most `max_seconds`; a timeout sets the host's stop."""
    box: dict = {}

    def target() -> None:
        try:
            box["result"] = agent(request, lang)
        except BaseException as e:                          # relayed to the caller below
            box["error"] = e

    worker = threading.Thread(target=target, daemon=True)
    worker.start()
    deadline = time.monotonic() + max_seconds
    while worker.is_alive() and time.monotonic() < deadline:
        _spin(0.05)                                         # the main thread keeps the system's events flowing, as in the app
    if worker.is_alive():
        host.stop()
        raise _Timeout()
    if "error" in box:
        raise box["error"]
    result = box.get("result")
    return result if isinstance(result, dict) else {}


def _evaluate(checks: tuple, state: State) -> Verdict:
    failures = []
    for name, arg in checks:
        ok, why = CHECKS[name](state, arg)
        if not ok:
            failures.append(why or name)
    if failures:
        return False, "; ".join(failures)
    return True, ""


def _spin(seconds: float) -> None:
    """Let the main thread's run loop turn a moment, or plain sleep where there is no such loop."""
    try:
        import Foundation
        Foundation.NSRunLoop.currentRunLoop().runUntilDate_(Foundation.NSDate.dateWithTimeIntervalSinceNow_(seconds))
    except Exception:  # noqa: BLE001
        time.sleep(seconds)


SETUP_FRONT_WAIT_IN_SECONDS = 6.0
SETUP_FRONT_POLL_IN_SECONDS = 0.4


class SetupFailed(Exception):
    pass


def _stage_checks(start: tuple[str, ...]) -> tuple:
    """The check the last open of the start lines must satisfy: that app (by bundle id) or page
    (by host, accepting a redirect on the same site) is in front."""
    line = next((line for line in reversed(start) if line.startswith(("open_app ", "open_path ", "open_url "))), "")
    if line.startswith("open_url "):
        host = (urlsplit(line[len('open_url "'):-1]).hostname or "").removeprefix("www.")
        return (("url_matches", rf"^https?://(?:www\.)?{re.escape(host)}(?::\d+)?(?:/|$)"),)
    if not line:
        return ()
    name = "Finder" if line.startswith("open_path ") else line[len('open_app "'):-1]
    return (("front_app", name),)


def _set_stage(task: Task, host: object, opening: State) -> None:
    for path, content in task.files:
        path = _expand(path, opening)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as file:
            file.write(content)

    command_target.clear()                      # the previous command's target is not this task's
    for line in task.start:
        result = host.run_line(_expand(line, opening))
        if result is not None and not result.ok:
            raise SetupFailed(f"start line {line!r} was not done: {result.detail}")


def run_task(task: Task, lang: str, agent: Callable[[str, str], dict], host: object) -> TaskResult:
    """Run one task and say whether the Mac ended in the state the task asked for.

    `agent(request, lang)` answers with the action lines it carried out (`done_lines`), the answer,
    the steps, the cloud calls and cost, the confirmations, the false activations and an error.
    `host` carries `run_line`, `state`, `tidy` and `stop`. A `follow` runs after the first and both
    are reported. A failed stage is a "setup failed"; a slow agent is a "timeout".
    """
    started = time.monotonic()
    result: dict[str, object] = {}
    steps, cloud_calls = 0, 0
    seconds: float | None = None
    setup_seconds: float | None = None
    ok, reason = False, ""

    try:
        opening = host.state()                              # the sandbox exists before the start lines
        request = _expand(task.say[lang], opening)
        _set_stage(task, host, opening)
        deadline = time.monotonic() + SETUP_FRONT_WAIT_IN_SECONDS
        checks = _stage_checks(task.start)
        while checks and not _evaluate(checks, host.state())[0]:
            if time.monotonic() >= deadline:
                raise SetupFailed("the app or page the stage opened is not in front")
            time.sleep(SETUP_FRONT_POLL_IN_SECONDS)
        USER.says_yes = set(task.says_yes)
        setup_seconds = round(time.monotonic() - started, 3)
        result = _agent_call(agent, request, lang, task.max_seconds, host)
        steps, cloud_calls = int(result.get("steps") or 0), int(result.get("cloud_calls") or 0)
        seconds = _optional_number(result.get("seconds"))
        if task.follow.get(lang) and not result.get("error"):
            result = _agent_call(agent, _expand(task.follow[lang], opening), lang, task.max_seconds, host)
            steps += int(result.get("steps") or 0)
            cloud_calls += int(result.get("cloud_calls") or 0)
            seconds = _sum_optional(seconds, _optional_number(result.get("seconds")))
        if result.get("error"):
            reason = str(result["error"])
        else:
            state = dict(host.state())
            state.setdefault("sandbox", opening.get("sandbox") or "")
            state["answer"] = str(result.get("answer") or "")
            state["steps"] = steps
            state["done_lines"] = list(result.get("done_lines") or [])
            ok, reason = _judge_task(task, state, host)

    except _Timeout:
        reason = "timeout"

    except Exception as e:                                  # a broken task never stops the run
        reason = f"{type(e).__name__}: {e}"

    finally:
        setup_failed = setup_seconds is None
        if setup_failed:
            setup_seconds = round(time.monotonic() - started, 3)
        command_target.clear()                      # the next task's start lines run with no target held
        host.tidy()

    return TaskResult(task.id, lang, ok, seconds, steps, cloud_calls,
                      _optional_number(result.get("cost_usd")), reason, task.tags, setup_seconds=setup_seconds,
                      setup_failed=int(setup_failed), confirmations=_optional_int(result.get("confirmations")),
                      false_activations=_optional_int(result.get("false_activations")),
                      ms_first_action=_optional_number(result.get("ms_first_action")),
                      ms_done=_optional_number(result.get("ms_done")),
                      no_effect_steps=_optional_int(result.get("no_effect_steps")))


def _judge_task(task: Task, state: State, host: object) -> Verdict:
    ok, reason = _evaluate(task.expect, state)
    for _ in range(4):
        if ok or state.get("front_app") not in getattr(host, "browsers", set)():
            break
        time.sleep(1.0)
        late = dict(host.state())
        late.update(sandbox=state["sandbox"], answer=state["answer"], steps=state["steps"],
                    done_lines=state["done_lines"])
        ok, reason = _evaluate(task.expect, late)

    return ok, reason


def _optional_number(measurement: object) -> float | None:
    if isinstance(measurement, bool) or not isinstance(measurement, (int, float)):
        return None

    return float(measurement)


def _sum_optional(left: float | None, right: float | None) -> float | None:
    """Add two reported numbers, keeping whichever side was reported and a real zero."""
    if left is None or right is None:
        return right if left is None else left
    return round(left + right, 3)


def _optional_int(value: object) -> int | None:
    """A count the agent reported, or None when the agent did not report it: never invented."""
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


# --- the report ----------------------------------------------------------------------------


def _pct(xs: list[float], q: float) -> float | None:
    return round(float(np.percentile(xs, q)), 1) if xs else None


def _share(passed: int, total: int) -> str:
    return f"{100 * passed / total:.0f}%" if total else "n/a"


def _duration(seconds: float | None) -> str:
    return "-" if seconds is None else f"{seconds:.1f}"


def report(results: list[TaskResult]) -> str:
    """One markdown row per task, the totals, and the same numbers split by tag."""
    rows = ["| task | ok | seconds | steps | cloud | no_effect_steps | why |", "|---|---|---:|---:|---:|---:|---|"]
    for r in results:
        why = str(r.reason).replace("|", "\\|")
        status = "setup failed" if r.setup_failed else ("ok" if r.ok else "BAD")
        rows.append(f"| {r.id} | {status} | {_duration(r.seconds)} | {r.steps} | "
                    f"{r.cloud_calls} | {r.no_effect_steps if r.no_effect_steps is not None else '-'} | {why} |")
    scored = [r for r in results if not r.setup_failed]
    passed = [r for r in scored if r.ok]
    secs = [r.seconds for r in passed if r.seconds is not None]
    cost = total_if_complete(r.cost_usd for r in scored)
    rows.append("")
    rows.append(f"tasks {len(results)} · success {_share(len(passed), len(scored))} "
                f"({len(passed)}/{len(scored)}) · seconds median {_pct(secs, 50)} · "
                f"p90 {_pct(secs, 90)} · cost {format_cost(cost)}")
    by_tag: dict[str, list[TaskResult]] = {}
    for r in scored:
        for tag in r.tags:
            by_tag.setdefault(tag, []).append(r)
    if by_tag:
        rows.append("")
        rows.append("| tag | n | success | median s |")
        rows.append("|---|---:|---:|---:|")
        for tag in sorted(by_tag):
            group = by_tag[tag]
            tags_passed = [r for r in group if r.ok]
            rows.append(f"| {tag} | {len(group)} | {_share(len(tags_passed), len(group))} | "
                        f"{_pct([r.seconds for r in tags_passed if r.seconds is not None], 50)} |")
    return "\n".join(rows)


# --- the real seams, filled by the integrator -----------------------------------------------


_REAL: dict = {}


def _real(args: argparse.Namespace) -> dict:
    """The product's own pieces, built once: reader, executor, selector and the command life cycle."""
    if _REAL:
        return _REAL
    import action as selector
    from runtime import axtree
    from runtime.executor import Executor
    from runtime.fast import Router
    from runtime.live import LiveCommand
    from runtime.planner import BrainError
    from runtime.safety import StopFlag
    from runtime.session import Session
    reader = axtree.make_reader()
    ex = Executor(reader, USER, StopFlag())
    session = Session(selector.make(args.brain), ex, reader, log=lambda *_: None)
    cloud = None
    if getattr(args, "routing", None):
        from benchmark.strategies import planner
        cloud = Session(planner(args.routing, ex.stop), ex, reader, log=lambda *_: None)
    elif args.brain in (None, "auto"):
        try:
            from runtime import cloud as cloud_choice
            cloud = Session(cloud_choice.planner(), ex, reader, log=lambda *_: None)     # FREEFALL_PLANNER=claude measures that one
        except BrainError as e:
            print(f"no cloud planner ({e}): measuring the local selector alone", file=sys.stderr)
    live = LiveCommand(session, ex, router=Router(), log=lambda *_: None, cloud=cloud)
    live.deliberate = True                    # the benchmark stands for a user holding the key
    _REAL.update(reader=reader, ex=ex, live=live)
    return _REAL


def real_agent(args: argparse.Namespace):
    """The product's task agent: a request as text through the same life cycle a spoken one takes."""
    from runtime.executor import DONE
    ctx = _real(args)

    def agent(request: str, lang: str) -> dict:
        live = ctx["live"]
        began = time.monotonic()
        ctx["ex"].stop.clear()
        live.start()
        live.last_site = None
        live.speech_started()
        rep = live.finish(request, lang)
        elapsed_in_seconds = time.monotonic() - began
        if getattr(args, "verbose", False):
            for a in rep.actions:
                print(f"      {a['t'] / 1e3:6.1f}s {a['source']:6s} {a['status']:8s} {a['line'][:100]}" + (f"   [{a['detail'][:60]}]" if a.get("detail") else ""), flush=True)
            if rep.answer:
                print(f"      answer: {rep.answer[:200]}", flush=True)
            if rep.error:
                print(f"      note: {rep.error[:200]}", flush=True)
            front = ctx["reader"].front() or {}
            print(f"      agent took {time.monotonic() - began:.1f}s; in front: {front.get('name')!r}", flush=True)
        return {"actions": [a["line"] for a in rep.actions],
                "done_lines": [a["line"] for a in rep.actions if a["status"] == DONE],
                "answer": rep.answer, "steps": len(rep.actions),
                "seconds": round(elapsed_in_seconds, 2),
                "ms_first_action": rep.ms_first_action, "ms_done": rep.ms_done,
                "no_effect_steps": count_no_effect_steps(live.brain_reports),
                "cloud_calls": rep.cloud_calls, "cost_usd": rep.cost_usd,
                "confirmations": sum(1 for a in rep.actions if a.get("risk")),
                "false_activations": len(rep.misfires),
                "error": "" if rep.actions or rep.answer else (rep.error or "nothing was done")}
    return agent


def read_window_text(pid: int) -> list[tuple[str, list[float]]]:
    """The text visible in the front window of `pid`, each with a box in screen points."""
    from runtime import vision
    if not vision.available():
        return []
    image, frame = vision.grab(pid)
    if image is None or not frame:
        return []
    origin_x, origin_y, width, height = frame
    found = vision.read_text(image, vision.settings()["languages"])
    return [(text, [origin_x + x * width, origin_y + y * height, w * width, h * height])
            for text, (x, y, w, h) in found]


class RealHost:
    """The real Mac: it reads the state the checks look at, runs the starting lines, and afterwards
    closes what the task opened and empties the scratch folder."""

    def __init__(self, ctx: dict):
        from benchmark.sandbox import create_sandbox
        self.ctx, self.sandbox = ctx, create_sandbox()
        # The tasks that fill a form do it with an invented person, never with the owner's own data.
        from runtime import me
        os.environ["FREEFALL_ME"] = os.path.join(ROOT, "data", "eval", "me.example.yaml")
        me.reload()
        self.baseline = self._running()
        self.finder_baseline = self._finder_windows()
        self.window = self._own_browser_window()

    def _own_browser_window(self):
        """The benchmark's own browser window, when the person already has that browser open."""
        from benchmark.browserwindow import BrowserWindow
        from runtime.fast import config, default_browser
        path = default_browser()
        if not path:
            return None
        from Foundation import NSBundle
        bundle = NSBundle.bundleWithPath_(path)
        bundle_id = str(bundle.bundleIdentifier()) if bundle is not None and bundle.bundleIdentifier() else ""
        family = (config().get("browser_scripting") or {}).get(bundle_id)
        if not family or bundle_id not in self.baseline:
            return None
        window = BrowserWindow(bundle_id, family)
        return window if window.ensure() else None

    def close(self) -> None:
        """The end of the run: the benchmark's own browser window is closed."""
        if self.window is not None:
            self.window.close()

    @staticmethod
    def _running() -> dict:
        from AppKit import NSApplicationActivationPolicyRegular, NSWorkspace
        return {str(a.bundleIdentifier()): a for a in NSWorkspace.sharedWorkspace().runningApplications()
                if a.activationPolicy() == NSApplicationActivationPolicyRegular and a.bundleIdentifier()}

    @staticmethod
    def browsers() -> set:
        from runtime.fast import config
        return set(config().get("browser_bundles") or ())

    def state(self) -> dict:
        from runtime import axtree, clipboard, pagetext
        from runtime.context import front_url
        os.makedirs(self.sandbox, exist_ok=True)
        reader = self.ctx["reader"]
        reader.pump(1.2)                                   # let the last action land
        snap = axtree.capture(reader)
        url = ""
        for _ in range(8):                                 # a page on its way in has no address for a moment
            try:
                url = front_url(reader) or ""
            except Exception:  # noqa: BLE001
                url = ""
            if url or (snap.app or {}).get("bundle_id", "") not in self.browsers():
                break
            reader.pump(0.4)
            snap = axtree.capture(reader)
        text = pagetext.read(reader, max_chars=12000).get("text", "")
        front_pid = (snap.app or {}).get("pid")
        visible_text = read_window_text(front_pid) if front_pid else []
        return {"url": url, "title": snap.window or "", "front_app": (snap.app or {}).get("bundle_id", ""),
                "front_name": (snap.app or {}).get("name", ""),
                "labels": [e.label for e in snap.elements if e.label and e.kind != "menu"] + list(snap.texts)
                          + [e.value for e in snap.elements if e.value],
                "page_text": text, "clipboard": clipboard.get(), "sandbox": self.sandbox,
                "seen_text": visible_text}

    def run_line(self, line: str) -> object:
        from runtime.actions import parse_line
        self.ctx["ex"].stop.clear()
        ex = self.ctx["ex"]
        result = ex.run(parse_line(line), None, "en")
        if ex.last_opened:
            ex.wait_front(ex.last_opened, 6.0)             # the stage is set with its app in front
        self.ctx["reader"].pump(2.5 if line.startswith("open_url") else 1.2)
        return result

    def stop(self) -> None:
        self.ctx["ex"].stop.set()

    def _finder_windows(self) -> set:
        import subprocess
        try:
            r = subprocess.run(["/usr/bin/osascript", "-e", 'tell application "Finder" to get id of every Finder window'],
                               capture_output=True, text=True, timeout=6)
            return {int(x) for x in r.stdout.replace(",", " ").split() if x.strip().isdigit()}
        except Exception:  # noqa: BLE001
            return set()

    def tidy(self) -> None:
        """Leave the Mac as it was: the apps this run opened are closed (asked first; one that does
        not answer within two seconds is ended, with its saved windows), and so are its Finder windows."""
        import shutil
        import subprocess
        reader = self.ctx["reader"]
        opened = {b: app for b, app in self._running().items() if b not in self.baseline}
        for bundle, app in opened.items():
            try:
                if bundle == "com.apple.TextEdit":         # its documents are closed unsaved, so quitting asks nothing
                    subprocess.run(["/usr/bin/osascript", "-e", 'with timeout of 3 seconds', "-e",
                                    'tell application id "com.apple.TextEdit" to close every document saving no', "-e", "end timeout"],
                                   capture_output=True, timeout=5)
                app.terminate()                             # a polite quit, of an app this benchmark opened
            except Exception:  # noqa: BLE001  tidying never fails a run
                pass
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline and any(not app.isTerminated() for app in opened.values()):
            reader.pump(0.1)
        for bundle, app in opened.items():
            try:
                if not app.isTerminated():
                    app.forceTerminate()
                    shutil.rmtree(os.path.expanduser(f"~/Library/Saved Application State/{bundle}.savedState"), ignore_errors=True)
            except Exception:  # noqa: BLE001
                pass
        extra = self._finder_windows() - self.finder_baseline
        if extra:
            script = 'tell application "Finder"\n' + "".join(f"try\nclose (Finder window id {i})\nend try\n" for i in sorted(extra)) + "end tell"
            try:
                subprocess.run(["/usr/bin/osascript", "-e", script], capture_output=True, timeout=8)
            except Exception:  # noqa: BLE001
                pass
        shutil.rmtree(self.sandbox, ignore_errors=True)
        if self.window is not None:
            if leave_full_screen(self.window.bundle_id):   # a task took a video full screen: the next one is not run there
                reader.pump(1.5)
            self.window.ensure()                           # the next task starts in the benchmark's own window
        reader.pump(0.8)


def leave_full_screen(bundle_id: str) -> int:
    """Take every window of an app out of full screen; how many were in it. Tidying never fails a run."""
    left = 0
    try:
        import ApplicationServices as AS
        from AppKit import NSRunningApplication
        for app in NSRunningApplication.runningApplicationsWithBundleIdentifier_(bundle_id):
            element = AS.AXUIElementCreateApplication(int(app.processIdentifier()))
            err, windows = AS.AXUIElementCopyAttributeValue(element, "AXWindows", None)
            for window in (windows or ()) if err == 0 else ():
                err, full = AS.AXUIElementCopyAttributeValue(window, "AXFullScreen", None)
                if err == 0 and full:
                    AS.AXUIElementSetAttributeValue(window, "AXFullScreen", False)
                    left += 1
    except Exception:  # noqa: BLE001
        pass
    return left


def real_host(args: argparse.Namespace):
    """The real Mac: accessibility, clipboard and the scratch sandbox."""
    return RealHost(_real(args))


def _select(tasks: list[Task], a: argparse.Namespace) -> list[Task]:
    if getattr(a, "skip_preapproved", False):
        pending = [task for task in tasks if not task.says_yes]
        if len(pending) != len(tasks):
            print(f"Skipped {len(tasks) - len(pending)} tasks with simulated consent.", file=sys.stderr)
        tasks = pending
    if a.only:
        tasks = [t for t in tasks if any(t.id.startswith(p) for p in a.only)]
    if a.tags:
        wanted = set(a.tags)
        tasks = [t for t in tasks if wanted & set(t.tags)]
    if a.limit:
        tasks = tasks[:a.limit]
    return tasks


def listing(tasks: list[Task]) -> str:
    """One line per task (its id, its tags and its Spanish request), then how many there are."""
    lines = [f"{task.id}  [{', '.join(task.tags)}]  {task.say['es']}" for task in tasks]
    lines.append(f"{len(tasks)} tasks")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m benchmark.tasks", description=__doc__.split("\n")[0])
    ap.add_argument("--lang", action="append", help="language code; repeat for several (default: es)")
    ap.add_argument("--file", default=TASKS_PATH)
    ap.add_argument("--skip-preapproved", action="store_true",
                    help="exclude tasks that simulate confirmation of sensitive actions")
    ap.add_argument("--only", action="append", help="only tasks whose id starts with this; repeatable")
    ap.add_argument("--tags", action="append", help="only tasks with this tag; repeatable")
    ap.add_argument("--limit", type=int, default=0)
    from benchmark.strategies import STRATEGIES
    ap.add_argument("--routing", choices=tuple(STRATEGIES), help="OpenRouter experiment for the automatic planner")
    ap.add_argument("--brain", default="auto", help="brain the agent plans with (default: auto)")
    ap.add_argument("--verbose", action="store_true", help="print every action of every task")
    ap.add_argument("--browser", default="default", help="browser the tasks open pages in (\"default\": the "
                    "system default browser)")
    ap.add_argument("--list", action="store_true", help="load and validate the file, print its tasks and stop "
                    "without running any")
    a = ap.parse_args(argv)

    if a.routing and a.brain != "auto":
        ap.error("--routing requires --brain auto")

    if a.list:
        print(listing(_select(load(a.file), a)))
        return 0
    if a.browser != "default":
        os.environ["FREEFALL_BROWSER"] = a.browser
    tasks = _select(load(a.file), a)
    kinds = {task.background is not None for task in tasks}
    if len(kinds) > 1:
        raise SystemExit("background tasks run on their own: pass --file data/eval/background_tasks.yaml")
    agent, host = real_agent(a), real_host(a)
    if True in kinds:
        agent, host = _real_background(a, host)
    try:
        return _run_languages(a, tasks, agent, host)
    finally:
        host.close()
        if a.routing:
            _REAL["live"].cloud.brain.controls.measurement.close()


def _real_background(a: argparse.Namespace, host: RealHost) -> tuple:
    """The product's agent and the real Mac for tasks run while the user's app stays in front."""
    from benchmark.background.host import RealBackgroundAgent, RealBackgroundHost, enable_background
    enable_background()
    return RealBackgroundAgent(_real(a), is_verbose=a.verbose), RealBackgroundHost(host)


def _run_one(task: Task, code: str, agent, host, watched: list) -> TaskResult:
    """Run one task; a background one also keeps its witness's verdict in `watched`."""
    if task.background is None:
        return run_task(task, code, agent, host)
    from benchmark.background.runner import run_background_task
    watched.append(run_background_task(task, code, agent, host))
    return watched[-1].result


def _run_languages(a: argparse.Namespace, tasks: list[Task], agent, host) -> int:
    for code in (a.lang or ["es"]):
        print(f"[{code}] {len(tasks)} tasks")
        results, watched = [], []
        for task in tasks:
            print(f"  {task.id}: {task.say[code]}", flush=True)
            results.append(_run_one(task, code, agent, host, watched))
            r = results[-1]
            duration = "-" if r.seconds is None else f"{_duration(r.seconds)}s"
            print(f"    {'ok ' if r.ok else 'BAD'} {duration} steps={r.steps} cloud={r.cloud_calls}"
                  + (f"   [{r.reason[:160]}]" if r.reason else ""), flush=True)
        print(report(results))
        if watched:
            from benchmark.background.report import report as background_report
            print()
            print(background_report(watched))
        os.makedirs(OUT, exist_ok=True)
        path = os.path.join(OUT, f"{'background' if watched else 'tasks'}.{code}.json")
        metadata = {}
        if getattr(a, "routing", None):
            metadata["routing"] = a.routing
            path = os.path.join(OUT, f"routing-{a.routing}-{time.time_ns()}.{code}.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({**metadata, "lang": code, "time": time.strftime("%Y-%m-%d %H:%M:%S"),
                       "tasks": [asdict(r) for r in results], "background": [asdict(w) for w in watched]},
                      f, ensure_ascii=False, indent=1)
        print(f"saved {os.path.relpath(path, ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
