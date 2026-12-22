from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import replace
from urllib.parse import urlsplit

from . import lang, references, risklabels, turncontext, visible
from .actions import Action
from .topic_history import TopicHistory
from .consent import SELECTABLE_KINDS
from .deixis.clauses import deictic_clauses
from .deixis.enums import Deed
from .deixis.lines import lines_for
from .deixis.schema import Pointed
from .fast import BRAIN, READY, Router, Step, config
from .grounding import MAXIMUM_LABELS, MAXIMUM_LENGTH, MINIMUM_LEAD, local_encoder, words
from .incremental.diff import is_inside
from .live_types import LiveReport
from .name_recovery import recover
from .plancontext import snapshot_is_current
from .routing import Request, Target
from .snapshot import Element, Snapshot

MINIMUM_CONFLICT = 0.55
MAXIMUM_REQUEST = 1024
NAMES_NO_CONTROL = frozenset(("goal", "none", "recipe", "repeat", "task"))    # "none": no rule knows what is asked


def supports_review(brain: object) -> bool:
    """Require a local model capable of both semantic comparison and span extraction."""
    return local_encoder(brain) is not None and callable(getattr(brain, "resolve_reference", None))


def _candidate(item: Element) -> bool:
    return (visible.available(item) and 0 < len(item.label.strip()) <= MAXIMUM_LENGTH
            and not risklabels.is_protected(item) and not risklabels.is_terminal(item))


def _named(text: str, label: str) -> bool:
    name = words(label)
    return bool(name) and f" {name} " in f" {words(text)} "


def _holds(control: Element, part: Element) -> bool:
    """Whether a named control is only a part of another one: the cell a row takes its name from."""
    is_drawn_inside = bool(control.frame and part.frame) and is_inside(part.frame, control.frame)

    return part.kind in SELECTABLE_KINDS and is_drawn_inside and _named(control.label, part.label)


def _proposal(action: Action) -> str:
    if action.verb == "open_url":
        try:
            return urlsplit(action.text or "").hostname or action.verb
        except ValueError:
            return action.verb
    if action.verb in ("open_app", "key", "window", "tab", "scroll") and action.text:
        return action.text
    return action.verb


class IntentReview:
    def __init__(self, capture: Callable[[], Snapshot]) -> None:
        self.capture = capture
        self.history = TopicHistory()
        self.control: turncontext.Focus | None = None
        self.end()

    def end(self) -> None:
        """Release the entire live request and any pending control identity."""
        self.active = False
        self.brain = self.reader = None
        self.text = self.code = self.destination = self.missing = ""
        self.steps: list[Step] = []
        self.anchor: turncontext.Anchor | None = None
        self.terms: frozenset[str] = frozenset()
        self.recalled: turncontext.Focus | None = None
        self.can_remember = False
        self.issued: set[str] = set()

    def clear(self) -> None:
        """Invalidate references on cancellation, shutdown or explicit erasure."""
        self.forget()
        self.end()

    def forget(self) -> None:
        """Discard both subjects and live identities at a privacy boundary."""
        self.control = None
        self.history.clear()

    def begin(self, brain: object, reader: object, text: str, code: str) -> None:
        """Associate every proposal with the complete masked utterance."""
        self.end()
        if not supports_review(brain):
            self.forget()
            return

        self.brain, self.reader = brain, reader
        self.text, self.code = text, code
        self.terms = references.unquoted(text, code)
        self.active = True

    def prepare(self, steps: list[Step], router: Router) -> list[Step]:
        """Look for direct evidence before accepting an approximate external destination."""
        if self.brain is None:
            return steps
        self.steps = steps
        self.issued = {step.line for step in steps if step.status == READY and step.line}
        if len(steps) != 1:
            self.forget()
            return steps

        step = steps[0]
        screen = self.capture()
        self.can_remember = turncontext.eligible(screen, self.text) and snapshot_is_current(screen, self.reader)
        if not self.can_remember:
            self.forget()
        if step.intent != "open" or step.remembered or step.ordinal or step.recipe or step.repeat:
            return steps

        code = router.language(step.text, self.code)
        clauses = router.clauses(step.text, code)
        if len(clauses) != 1:
            return steps
        _, width, tokens, _, _ = clauses[0]
        pack = router.pack(code)
        name = " ".join(router._clean(pack, tokens[width:]))
        if not name or name in pack.references or name in pack.search_references:
            return steps
        if step.status == READY and (name in config()["sites"] or name in router._apps_index() or name in pack.aliases):
            return steps

        self.destination = name
        if not any(visible.entry(item) and _candidate(item) and words(item.label) == words(name)
                   for item in screen.elements):
            if step.status == BRAIN and (line := recover(name, router, code, screen, self.brain)):
                self.steps = [replace(step, status=READY, line=line)]
                self.issued = {line}
                return self.steps
            return steps

        request = Request(Target.TOPIC, frozenset(name.split()))
        self.issued = set()
        return [replace(step, status=BRAIN, line=None, control=request)]

    def unclear(self) -> str:
        """Ask for the destination without echoing a potentially sensitive name."""
        return lang.load(self.code).fast["hearing_question"]

    def topic(self, step: Step) -> str:
        """Resolve a previous subject only in a still eligible context."""
        if not self.can_remember or not step.reference or step.reference.source:
            return ""
        self.recalled = self.history.select(step.reference.description, self.brain)
        return self.recalled.topic if self.recalled else ""

    def pointed(self, step: Step, router: Router) -> Pointed | None:
        """Rebind a spoken reference to one unchanged, previously acted-on control."""
        if not self.brain:
            return None
        clauses = deictic_clauses(step.text, self.code, router)
        if not clauses or len(clauses) != 1:
            return None
        self.missing = visible.missing(Target.TOPIC, self.code)
        if not self.control or not self.control.anchor or not self.control.current():
            return None
        if clauses[0].deed in (Deed.DELETE, Deed.PASTE):
            return None

        screen = self.capture()
        if not turncontext.eligible(screen, step.text) or not snapshot_is_current(screen, self.reader):
            return None
        matches = [item for item in screen.elements if _candidate(item)
                   and turncontext.Anchor.capture(screen, item) == self.control.anchor]
        if len(matches) != 1:
            return None

        lines = lines_for(clauses[0].deed, matches[0])
        return Pointed(lines, 1, True, screen) if lines else None

    def allows(self, action: Action, snapshot: Snapshot | None) -> bool:
        """Veto contradictory proposals without ever authorizing an effect. With no command
        running there is nothing to review: a caller that is not a command (a live conversation,
        the MCP server) acts freely, while a command whose review has no words yet stays closed."""
        if not self.active:
            return True
        if self.brain is None or not self.text:
            return False
        if action.line() in self.issued:
            return True
        screen = snapshot if snapshot is not None else self.capture()
        if references.unresolved(action, screen, self.terms):
            return False

        if self._contradicts(action, screen):
            return False
        if self.can_remember and action.target is not None and turncontext.eligible(screen, self.text):
            selected = screen.get(action.target)
            if selected and _candidate(selected):
                self.anchor = turncontext.Anchor.capture(screen, selected)
        return True

    def _contradicts(self, action: Action, screen: Snapshot) -> bool:
        """Whether the request names another control much better. The encoder is asked only when it can decide."""
        if len(self.steps) != 1 or self.steps[0].intent in NAMES_NO_CONTROL:
            return False
        if action.verb == "open_app" and self.destination and self.steps[0].status == BRAIN:
            if words(action.text or "") != words(self.destination):
                return True

        opens_destination = action.verb in ("open_app", "open_url") and bool(self.destination)
        items = self._controls(action, screen)
        rivals = self._rivals(items, opens_destination)
        if action.start is not None or self.steps[0].ordinal or not rivals:
            return False
        if not opens_destination and action.target != items[0].id:
            return False

        scores = self._scores(action, items, screen)
        if scores is None:
            return True
        best = max(range(len(items)), key=scores.__getitem__)
        selected = scores[-1] if opens_destination else scores[0]
        return best in rivals and scores[best] >= MINIMUM_CONFLICT and scores[best] - selected >= MINIMUM_LEAD

    def _controls(self, action: Action, screen: Snapshot) -> list[Element]:
        """The controls worth comparing: the one acted on, then those the request names, then the rest."""
        items = [item for item in screen.elements if _candidate(item)]
        items.sort(key=lambda item: (item.id != action.target, not _named(self.text, item.label)))

        return items[:MAXIMUM_LABELS]

    def _rivals(self, items: list[Element], opens_destination: bool) -> set[int]:
        """The places of the other controls that the request names in full."""
        return {index for index, item in enumerate(items) if (index or opens_destination)
                and _named(self.text, item.label) and not _holds(items[0], item)}

    def _scores(self, action: Action, items: list[Element], screen: Snapshot) -> list[float] | None:
        """How close the request is to each control, the app and the proposal; None when they cannot be compared."""
        app = str(screen.app.get("name") or screen.app.get("bundle_id") or "")
        labels = [item.label.strip() for item in items]
        labels.extend([app[:MAXIMUM_LENGTH] or action.verb, _proposal(action)[:MAXIMUM_LENGTH]])
        try:
            scores = self.brain.similarities(self.text[:MAXIMUM_REQUEST], labels)
        except (RuntimeError, ValueError, OSError):
            return None

        return scores if len(scores) == len(labels) and all(math.isfinite(score) for score in scores) else None

    def complete(self, report: LiveReport, router: Router, stopped: bool) -> None:
        """Advance conversation focus only after the action has completed."""
        failed = report.error or report.refused or report.misfires or not report.finished
        safe = all(item["status"] in ("done", "noop") and not item.get("risk") for item in report.actions)
        if stopped or not self.can_remember or failed or not safe:
            self.forget()
            return

        if self.steps[0].intent == "scroll":
            return
        self.control = None
        if self.recalled and report.actions:
            self.history.remember(self.recalled)
            return
        focus = turncontext.remember(report, self.steps, self.brain, router, self.anchor)
        if focus:
            self.history.remember(focus)
            if focus.anchor:
                self.control = focus
