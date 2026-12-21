from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import SplitResult, parse_qsl, quote, urlencode, urlsplit, urlunsplit

from .. import safety
from ..actions import ParseError, parse_line
from ..lang import fold
from ..plan_urls import clean_url, is_private_place, is_replayable_url
from ..snapshot import Element, Snapshot
from .schema import (ELEMENT_VERBS, MAX_LABEL_CHARACTERS, MAX_NAME_CHARACTERS, MAX_STEPS, OPENING_VERBS,
                     PLANNER, SAFE_KEYS, Routine, RoutineStep, fold_name)

DONE = "done"
IGNORED_STATUSES = frozenset({"noop", "skipped"})
SUCCESSFUL_STATUSES = frozenset({DONE, *IGNORED_STATUSES})
SECURE_KINDS = frozenset({"securefield"})
RISKY_RISKS = frozenset({"credentials", "delete", "pay", "send", "terminal", "install"})
EDIT_KINDS = frozenset({"textfield", "textarea", "searchfield"})
ADDRESS_SCHEMES = frozenset({"http", "https"})
KEEP_QUERY_PARAMETERS_KEY = "keep_query_parameters"


@dataclass(frozen=True)
class SessionAction:
    line: str
    status: str
    risk: str | None = None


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
    name types the same word back. The page address is stored without credentials, query or
    fragment, so a routine that needs its query hands back to the planner instead.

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
    return Routine(name=chosen, app=finished.app.strip(), place=_clean_place(finished.place),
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


def _steps(name: str, finished: Finished) -> list[RoutineStep]:
    by_id = {element.id: element for element in finished.elements}
    request_words = [fold(word) for word in finished.request.split()]
    name_words = name.split()
    steps: list[RoutineStep] = []
    for action in finished.actions:
        if action.status in IGNORED_STATUSES:
            continue
        if len(steps) >= MAX_STEPS - 1:
            steps.append(RoutineStep(verb=PLANNER))
            break
        step = _step(action.line, request_words, name_words, by_id)
        if step is None:
            steps.append(RoutineStep(verb=PLANNER))
            break
        steps.append(step)
    return steps


def _step(line: str, request_words: list[str], name_words: list[str],
          by_id: dict[int, Element]) -> RoutineStep | None:
    try:
        action = parse_line(line)
    except ParseError:
        return None
    if action is None:
        return None
    if action.verb in ELEMENT_VERBS:
        return _element_step(action.verb, action.target, by_id)
    if action.verb == "type":
        return _type_step(action.text, action.target, request_words, name_words, by_id)
    if action.verb == "key" and (action.text or "") in SAFE_KEYS:
        return RoutineStep(verb="key", text=action.text or "")
    if action.verb in OPENING_VERBS:
        return _opening_step(action.verb, action.text)
    return None


def _element_step(verb: str, target: int | None, by_id: dict[int, Element]) -> RoutineStep | None:
    element = by_id.get(target) if target is not None else None
    if element is None or element.secure or element.kind in SECURE_KINDS:
        return None
    label = element.label.strip()
    if not label or len(label) > MAX_LABEL_CHARACTERS:
        return None
    return RoutineStep(verb=verb, role=element.kind, label=label)


def _type_step(text: str | None, target: int | None, request_words: list[str],
               name_words: list[str], by_id: dict[int, Element]) -> RoutineStep | None:
    word = fold(text or "")
    if not word or word not in request_words or word not in name_words:
        return None
    ordinal = name_words.index(word) + 1
    target_role = ""
    target_label = ""
    if target is not None:
        element = by_id.get(target)
        if element is not None and element.kind in EDIT_KINDS:
            target_role = element.kind
            target_label = element.label.strip()
    if not target_role or not target_label:
        return None
    return RoutineStep(verb="type", ordinal=ordinal, target_role=target_role, target_label=target_label)


def _opening_step(verb: str, text: str | None) -> RoutineStep | None:
    value = (text or "").strip()
    if not value:
        return None
    if verb == "open_url" and not is_replayable_url(value):
        return None
    return RoutineStep(verb=verb, text=value)


def _clean_place(place: str) -> str:
    """The page address to keep: no credentials, no query, no fragment.

    The query and fragment are dropped unless `data/fast.yaml` names the parameters a replay
    needs to reach the same place. An address the project's URL masking refuses keeps nothing,
    and a routine that cannot be replayed without its query hands back to the planner instead.
    """
    value = place.strip()
    if not value:
        return ""
    parts = urlsplit(value)
    if parts.scheme not in ADDRESS_SCHEMES or not parts.netloc:
        return value
    kept = _kept_query_parameters()
    if kept and clean_url(value) is None:
        kept = frozenset()
    return _address_without_extras(parts, kept)


def _address_without_extras(parts: SplitResult, kept: frozenset[str]) -> str:
    authority = parts.netloc.rsplit("@", 1)[-1]
    parameters = [(name, value) for name, value in parse_qsl(parts.query, keep_blank_values=True)
                  if name in kept]
    query = urlencode(parameters, quote_via=quote) if parameters else ""
    return urlunsplit((parts.scheme, authority, parts.path, query, ""))


def _kept_query_parameters() -> frozenset[str]:
    from ..fast import config

    block = config().get("routines")
    if not isinstance(block, dict):
        return frozenset()
    names = block.get(KEEP_QUERY_PARAMETERS_KEY)
    if not isinstance(names, list):
        return frozenset()
    return frozenset(name for name in names if isinstance(name, str) and name)
