from __future__ import annotations

from dataclasses import dataclass

from .. import safety
from ..actions import Action, ParseError, parse_line
from ..lang import fold
from ..plan_urls import is_private_place, is_replayable_url
from ..snapshot import Element, Snapshot
from .schema import (ELEMENT_VERBS, MAX_LABEL_CHARACTERS, MAX_NAME_CHARACTERS, MAX_STEPS, OPENING_VERBS,
                     PLANNER, SAFE_KEYS, Routine, RoutineStep, fold_name)

DONE = "done"
IGNORED_STATUSES = frozenset({"noop", "skipped"})
SUCCESSFUL_STATUSES = frozenset({DONE, *IGNORED_STATUSES})
SECURE_KINDS = frozenset({"securefield"})
RISKY_RISKS = frozenset({"credentials", "delete", "pay", "send", "terminal", "install"})
EDIT_KINDS = frozenset({"textfield", "textarea", "searchfield"})


@dataclass(frozen=True)
class SessionAction:
    line: str
    status: str
    risk: str | None = None
    kind: str = ""
    label: str = ""


@dataclass(frozen=True)
class Finished:
    request: str
    lang: str
    app: str
    place: str
    actions: tuple[SessionAction, ...]
    elements: tuple[Element, ...]
    refused: bool = False
    private: bool = False


def build(name: str, finished: Finished) -> Routine | None:
    """Build the routine for a finished session, or None when it must not be saved.

    A report is refused whole when its confirmation was refused, its front was private, or any
    acknowledged action is risky as `runtime/safety.py` classifies it. A step that cannot be
    replayed (an unlabelled control, typed text that is not a word of the request and of the
    name, a key outside the safe set) becomes a hand-back step and everything after it is dropped.
    Typed text is stored as the ordinal of its word in the routine's name, so a replay of the same
    name types the same word back.

    Args:
        name: The name the user saved the task under.
        finished: What the session did, the elements it acted on and where it ran.

    Returns:
        The routine, or None.
    """
    chosen = fold_name(name)
    if not _is_saveable(chosen, finished):
        return None
    steps = _steps(chosen, finished)
    if not steps:
        return None
    return Routine(name=chosen, app=finished.app.strip(), place=finished.place.strip(),
                   lang=finished.lang, steps=tuple(steps))


def _is_saveable(name: str, finished: Finished) -> bool:
    if not name or len(name) > MAX_NAME_CHARACTERS:
        return False
    if finished.refused or finished.private or is_private_place(finished.place, finished.app):
        return False
    if not any(action.status == DONE for action in finished.actions):
        return False
    if any(action.status not in SUCCESSFUL_STATUSES for action in finished.actions):
        return False
    snapshot = _snapshot(finished)
    for action in finished.actions:
        if action.status != DONE:
            continue
        has_risk = action.risk is not None and action.risk != ""
        if has_risk:
            if action.risk in RISKY_RISKS:
                return False
        elif not _is_safe(action, snapshot):
            return False
    return True


def _is_safe(action: SessionAction, snapshot: Snapshot) -> bool:
    """Whether an action carries no local risk on the screen it was executed on."""
    try:
        parsed = parse_line(action.line)
    except ParseError:
        return False
    if parsed is None:
        return False
    return safety.classify(parsed, snapshot) is None


def _snapshot(finished: Finished) -> Snapshot:
    return Snapshot(app={"name": "", "bundle_id": finished.app}, elements=list(finished.elements))


@dataclass(frozen=True)
class _Words:
    request: list[str]
    name: list[str]


@dataclass(frozen=True)
class _Acted:
    parsed: Action
    session: SessionAction


def _steps(name: str, finished: Finished) -> list[RoutineStep]:
    by_id = {element.id: element for element in finished.elements}
    words = _Words([fold(word) for word in finished.request.split()], name.split())
    steps: list[RoutineStep] = []
    for action in finished.actions:
        if action.status in IGNORED_STATUSES:
            continue
        if len(steps) >= MAX_STEPS - 1:
            steps.append(RoutineStep(verb=PLANNER))
            break
        step = _step(action, words, by_id)
        if step is None:
            steps.append(RoutineStep(verb=PLANNER))
            break
        steps.append(step)
    return steps


def _step(action: SessionAction, words: _Words, by_id: dict[int, Element]) -> RoutineStep | None:
    try:
        parsed = parse_line(action.line)
    except ParseError:
        return None
    if parsed is None:
        return None
    acted = _Acted(parsed, action)
    if parsed.verb in ELEMENT_VERBS:
        return _element_step(acted, by_id)
    if parsed.verb == "type":
        return _type_step(acted, words, by_id)
    if parsed.verb == "key" and (parsed.text or "") in SAFE_KEYS:
        return RoutineStep(verb="key", text=parsed.text or "")
    if parsed.verb in OPENING_VERBS:
        return _opening_step(parsed.verb, parsed.text)
    return None


def _acted_on(acted: _Acted, by_id: dict[int, Element]) -> tuple[str, str, bool]:
    """The element an action acted on: the kind and label the report kept, else the read snapshot."""
    if acted.session.kind:
        return acted.session.kind, acted.session.label, acted.session.kind in SECURE_KINDS
    element = by_id.get(acted.parsed.target) if acted.parsed.target is not None else None
    if element is None:
        return "", "", False
    return element.kind, element.label, element.secure or element.kind in SECURE_KINDS


def _element_step(acted: _Acted, by_id: dict[int, Element]) -> RoutineStep | None:
    kind, label, secure = _acted_on(acted, by_id)
    if secure or not kind:
        return None
    label = label.strip()
    if not label or len(label) > MAX_LABEL_CHARACTERS:
        return None
    return RoutineStep(verb=acted.parsed.verb, role=kind, label=label)


def _type_step(acted: _Acted, words: _Words, by_id: dict[int, Element]) -> RoutineStep | None:
    word = fold(acted.parsed.text or "")
    if not word or word not in words.request or word not in words.name:
        return None
    ordinal = words.name.index(word) + 1
    kind, label, secure = _acted_on(acted, by_id)
    if secure or kind not in EDIT_KINDS:
        return None
    label = label.strip()
    if not label:
        return None
    return RoutineStep(verb="type", ordinal=ordinal, target_role=kind, target_label=label)


def _opening_step(verb: str, text: str | None) -> RoutineStep | None:
    value = (text or "").strip()
    if not value:
        return None
    if verb == "open_url" and not is_replayable_url(value):
        return None
    return RoutineStep(verb=verb, text=value)
