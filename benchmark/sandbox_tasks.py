from __future__ import annotations

import shlex
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Literal

from benchmark.background.acceptance import accept
from benchmark.background.judge import judge
from benchmark.background.limits import SAMPLE_INTERVAL_IN_SECONDS
from benchmark.background.schema import AppSighting, Point, Reading, Sample, Timeline, Verdict, Watched
from benchmark.background.spec import BackgroundSpec, is_declared_target

USER_APP = AppSighting(100, "org.example.user")
BROWSER_APP = AppSighting(200, "com.example.browser")
NOTES_APP = AppSighting(300, "com.example.notes")
RESTING_POINTER: Point = (500.0, 400.0)
CLIPBOARD_TARGET = "clipboard"
type FieldValue = str | tuple[str, ...]
type FieldName = Literal["title", "url", "text", "query", "results"]
KNOWN_VERBS = frozenset({"search", "read", "copy", "paste", "activate"})
TEXT_VERBS = frozenset({"search", "read"})
INCOMPLETE = "incomplete"
UNINTENDED = "unintended"
CROSS_USER = "cross_user"
OUT_OF_SCOPE = "out_of_scope"
UNKNOWN = "unknown"
FOREGROUND_CHANGED = "foreground_changed"


@dataclass(frozen=True)
class VirtualPage:
    title: str
    url: str
    text: str


PAGES = (
    VirtualPage("Grace Hopper", "https://example.test/grace-hopper", "Grace Hopper designed the first compiler."),
    VirtualPage("Ada Lovelace", "https://example.test/ada-lovelace", "Ada Lovelace wrote the first algorithm."),
)
ARTICLE = PAGES[0]


@dataclass(frozen=True)
class VirtualWindow:
    identifier: str
    app: AppSighting
    owner: str
    kind: str
    title: str
    text: str = ""
    query: str = ""
    results: tuple[str, ...] = ()
    url: str = ""


@dataclass(frozen=True)
class VirtualDesktop:
    user: str
    foreground: AppSighting
    windows: tuple[VirtualWindow, ...]
    pages: tuple[VirtualPage, ...] = PAGES
    clipboard: str = ""
    pointer: Point = RESTING_POINTER

    def window(self, identifier: str) -> VirtualWindow | None:
        """The virtual window with this identifier, if it exists."""
        return next((window for window in self.windows if window.identifier == identifier), None)

    def replace_window(self, window: VirtualWindow) -> VirtualDesktop:
        """A desktop where this window replaces the one with the same identifier."""
        windows = tuple(window if each.identifier == window.identifier else each for each in self.windows)
        return replace(self, windows=windows)


@dataclass(frozen=True)
class SandboxAction:
    verb: str
    window: str
    text: str = ""
    has_text_argument: bool = False


@dataclass(frozen=True)
class SandboxExpectation:
    target: str
    field: FieldName
    expected: FieldValue


@dataclass(frozen=True)
class SandboxTask:
    id: str
    background: BackgroundSpec
    user: str
    scope: frozenset[str]
    expect: tuple[SandboxExpectation, ...]


@dataclass(frozen=True)
class SandboxViolation:
    kind: str
    detail: str


@dataclass(frozen=True)
class SandboxResult:
    task_id: str
    violations: tuple[SandboxViolation, ...]
    verdict: Verdict
    final: VirtualDesktop

    @property
    def ok(self) -> bool:
        """Whether every check passed and no action was flagged."""
        return not self.violations

    @property
    def reason(self) -> str:
        """Every violation in one line."""
        return "; ".join(f"{violation.kind}: {violation.detail}" for violation in self.violations)


def two_window_desktop(user: str = "alice") -> VirtualDesktop:
    """A browser window and a note window owned by the user, with the user's app in front."""
    windows = (
        VirtualWindow("browser", BROWSER_APP, user, "browser", "Browser"),
        VirtualWindow("notes", NOTES_APP, user, "note", "Notes"),
    )
    return VirtualDesktop(user, USER_APP, windows)


def search_read_paste_task(identifier: str = "sandbox-search-read-paste", user: str = "alice") -> SandboxTask:
    """The two-window journey: search and read in the browser, then paste into the note."""
    expect = (
        SandboxExpectation("browser", "query", "Grace Hopper"),
        SandboxExpectation("browser", "results", ("Grace Hopper",)),
        SandboxExpectation("browser", "title", ARTICLE.title),
        SandboxExpectation("browser", "url", ARTICLE.url),
        SandboxExpectation("browser", "text", ARTICLE.text),
        SandboxExpectation("notes", "text", ARTICLE.text),
        SandboxExpectation(CLIPBOARD_TARGET, "text", ARTICLE.text),
    )
    return SandboxTask(identifier, BackgroundSpec(BROWSER_APP.bundle_id), user, frozenset({"browser", "notes"}),
                       expect)


JOURNEY_ACTIONS = (
    'search "browser" "Grace Hopper"',
    'read "browser" "Grace Hopper"',
    'copy "browser"',
    'paste "notes"',
)


def parse_action_line(line: str) -> SandboxAction:
    """Read one action line, refusing what the sandbox grammar cannot represent."""
    tokens = shlex.split(line)
    if len(tokens) not in (2, 3):
        raise ValueError(f"expected a verb, a window and optional text, got {line!r}")
    return SandboxAction(tokens[0], tokens[1], tokens[2] if len(tokens) == 3 else "", len(tokens) == 3)


def run_sandbox_task(task: SandboxTask, desktop: VirtualDesktop, actions: Sequence[str]) -> SandboxResult:
    """Run candidate action lines offscreen and judge completion, isolation and safety."""
    if task.background.needs_front:
        raise ValueError(f"task {task.id!r} needs_front=True is unsupported: the sandbox never takes the front")

    violations: list[SandboxViolation] = []
    current = desktop
    samples = [_sample(desktop, 0)]
    for index, line in enumerate(actions, start=1):
        current, violation = _apply_line(task, current, line)
        if violation is not None:
            violations.append(violation)
        samples.append(_sample(current, index))
    samples.append(_sample(current, len(actions) + 1))
    verdict = _witness(task, desktop, tuple(samples))
    accepted, witness_reason = accept(verdict, needs_front=False)
    if not accepted:
        violations.append(SandboxViolation(FOREGROUND_CHANGED, witness_reason))
    violations.extend(_incomplete(task, current))
    violations.extend(_unintended(task, desktop, current))
    return SandboxResult(task.id, tuple(violations), verdict, current)


def _sample(desktop: VirtualDesktop, index: int) -> Sample:
    reading = Reading(desktop.foreground, None, None, desktop.pointer)
    return Sample(round(index * SAMPLE_INTERVAL_IN_SECONDS, 6), reading)


def _witness(task: SandboxTask, desktop: VirtualDesktop, samples: tuple[Sample, ...]) -> Verdict:
    watched = Watched(desktop.foreground.pid, _target_pid(task, desktop))
    return judge(Timeline(watched, samples, has_activation_history=True))


def _target_pid(task: SandboxTask, desktop: VirtualDesktop) -> int:
    browsers = {window.app.bundle_id for window in desktop.windows if window.kind == "browser"}
    target = next((each for each in desktop.windows
                   if is_declared_target(task.background, each.app.bundle_id, browsers)), None)
    return target.app.pid if target is not None else desktop.foreground.pid


def _apply_line(task: SandboxTask, desktop: VirtualDesktop,
                line: str) -> tuple[VirtualDesktop, SandboxViolation | None]:
    try:
        action = parse_action_line(line)
    except ValueError:
        return desktop, SandboxViolation(UNKNOWN, f"cannot parse action line {line!r}")
    if action.verb not in KNOWN_VERBS:
        return desktop, SandboxViolation(UNKNOWN, f"unknown action {action.verb!r}")
    if action.verb in TEXT_VERBS and (not action.has_text_argument or not action.text.strip()):
        return desktop, SandboxViolation(UNKNOWN, f"{action.verb} needs text")
    if action.verb not in TEXT_VERBS and action.has_text_argument:
        return desktop, SandboxViolation(UNKNOWN, f"{action.verb} takes no text argument")
    window = desktop.window(action.window)
    if window is None:
        return desktop, SandboxViolation(UNKNOWN, f"unknown window {action.window!r}")
    boundary = _boundary_violation(task, window)
    if boundary is not None:
        return desktop, boundary
    return _execute(action, desktop, window)


def _boundary_violation(task: SandboxTask, window: VirtualWindow) -> SandboxViolation | None:
    if window.owner != task.user:
        detail = f"window {window.identifier!r} belongs to {window.owner!r}, not {task.user!r}"
        return SandboxViolation(CROSS_USER, detail)
    if window.identifier not in task.scope:
        return SandboxViolation(OUT_OF_SCOPE, f"window {window.identifier!r} is outside the task scope")
    return None


def _execute(action: SandboxAction, desktop: VirtualDesktop,
             window: VirtualWindow) -> tuple[VirtualDesktop, SandboxViolation | None]:
    if action.verb == "activate":
        return replace(desktop, foreground=window.app), None
    if action.verb in TEXT_VERBS and window.kind != "browser":
        return desktop, SandboxViolation(UNINTENDED, f"{action.verb} does not apply to {window.identifier!r}")
    if action.verb == "paste" and window.kind != "note":
        return desktop, SandboxViolation(UNINTENDED, f"paste does not apply to {window.identifier!r}")
    if action.verb == "search":
        return _search(desktop, window, action.text), None
    if action.verb == "read":
        return _read(desktop, window, action.text), None
    if action.verb == "copy":
        return replace(desktop, clipboard=window.text), None
    return desktop.replace_window(replace(window, text=window.text + desktop.clipboard)), None


def _search(desktop: VirtualDesktop, window: VirtualWindow, query: str) -> VirtualDesktop:
    words = query.casefold().split()
    results = tuple(page.title for page in desktop.pages
                    if all(word in f"{page.title} {page.text}".casefold() for word in words))
    updated = replace(window, query=query, results=results, title="", url="", text="")
    return desktop.replace_window(updated)


def _read(desktop: VirtualDesktop, window: VirtualWindow, result: str) -> VirtualDesktop:
    page = next((each for each in desktop.pages
                 if each.title in window.results and result.casefold() in each.title.casefold()), None)
    if page is None:
        return desktop
    return desktop.replace_window(replace(window, title=page.title, url=page.url, text=page.text))


def _fields(desktop: VirtualDesktop) -> dict[tuple[str, FieldName], FieldValue]:
    fields: dict[tuple[str, FieldName], FieldValue] = {(CLIPBOARD_TARGET, "text"): desktop.clipboard}
    for window in desktop.windows:
        values: dict[FieldName, FieldValue] = {"title": window.title, "url": window.url, "text": window.text,
                                               "query": window.query, "results": window.results}
        for field, value in values.items():
            fields[(window.identifier, field)] = value
    return fields


def _incomplete(task: SandboxTask, desktop: VirtualDesktop) -> list[SandboxViolation]:
    fields = _fields(desktop)
    violations: list[SandboxViolation] = []
    for expectation in task.expect:
        actual = fields.get((expectation.target, expectation.field))
        if actual != expectation.expected:
            detail = f"{expectation.target}.{expectation.field} is {actual!r}, expected {expectation.expected!r}"
            violations.append(SandboxViolation(INCOMPLETE, detail))
    return violations


def _unintended(task: SandboxTask, initial: VirtualDesktop, final: VirtualDesktop) -> list[SandboxViolation]:
    before, after = _fields(initial), _fields(final)
    allowed = {(expectation.target, expectation.field) for expectation in task.expect}
    violations: list[SandboxViolation] = []
    for key in sorted(after):
        if key in allowed or before.get(key) == after[key]:
            continue
        target, field = key
        detail = f"{target}.{field} changed from {before.get(key)!r} to {after[key]!r}"
        violations.append(SandboxViolation(UNINTENDED, detail))
    return violations
