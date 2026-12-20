from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import replace
from urllib.parse import urlsplit

from . import lang, references, risklabels, turncontext, visible
from .actions import Action
from .deixis.clauses import deictic_clauses
from .deixis.enums import Deed
from .deixis.lines import lines_for
from .deixis.schema import Pointed
from .fast import BRAIN, READY, Router, Step, config
from .grounding import MAXIMUM_LABELS, MAXIMUM_LENGTH, MINIMUM_LEAD, local_encoder, words
from .live_types import LiveReport
from .name_recovery import recover
from .plancontext import snapshot_is_current
from .routing import Request, Target
from .snapshot import Element, Snapshot

MINIMUM_CONFLICT = 0.55
MAXIMUM_REQUEST = 1024


def supports_review(brain: object) -> bool:
    """Require a local model capable of both semantic comparison and span extraction."""
    return local_encoder(brain) is not None and callable(getattr(brain, "resolve_reference", None))


def _candidate(item: Element) -> bool:
    return (visible.available(item) and 0 < len(item.label.strip()) <= MAXIMUM_LENGTH
            and not risklabels.is_protected(item) and not risklabels.is_terminal(item))


def _named(text: str, label: str) -> bool:
    name = words(label)
    return bool(name) and f" {name} " in f" {words(text)} "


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
        self.previous: turncontext.Focus | None = None
        self.end()

    def end(self) -> None:
        """Release the entire live request and any pending control identity."""
        self.brain = self.reader = None
        self.text = self.code = self.destination = self.missing = ""
        self.steps: list[Step] = []
        self.anchor: turncontext.Anchor | None = None
        self.terms: frozenset[str] = frozenset()
        self.can_remember = False

    def clear(self) -> None:
        """Invalidate references on cancellation, shutdown or explicit erasure."""
        self.previous = None
        self.end()

    def begin(self, brain: object, reader: object, text: str, code: str) -> None:
        """Associate every proposal with the complete masked utterance."""
        self.end()
        if not supports_review(brain):
            self.previous = None
            return

        self.brain, self.reader = brain, reader
        self.text, self.code = text, code
        self.terms = references.unquoted(text, code)

    def prepare(self, steps: list[Step], router: Router) -> list[Step]:
        """Look for direct evidence before accepting an approximate external destination."""
        if self.brain is None:
            return steps
        self.steps = steps
        if len(steps) != 1 or (steps[0].is_private and not steps[0].reference):
            self.previous = None
            return steps

        step = steps[0]
        screen = self.capture()
        self.can_remember = turncontext.eligible(screen, self.text) and snapshot_is_current(screen, self.reader)
        if not self.can_remember or not self.previous or not self.previous.current():
            self.previous = None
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
                return self.steps
            return steps

        request = Request(Target.TOPIC, frozenset(name.split()))
        return [replace(step, status=BRAIN, line=None, control=request)]

    def unclear(self) -> str:
        """Ask for the destination without echoing a potentially sensitive name."""
        return lang.load(self.code).fast["hearing_question"]

    def topic(self) -> str:
        """Resolve a previous subject only in a still eligible context."""
        return self.previous.topic if self.previous and self.previous.current() else ""

    def pointed(self, step: Step, router: Router) -> Pointed | None:
        """Rebind a spoken reference to one unchanged, previously acted-on control."""
        if not self.brain:
            return None
        clauses = deictic_clauses(step.text, self.code, router)
        if not clauses or len(clauses) != 1:
            return None
        self.missing = visible.missing(Target.TOPIC, self.code)
        if not self.previous or not self.previous.anchor or not self.previous.current():
            return None
        if clauses[0].deed in (Deed.DELETE, Deed.PASTE):
            return None

        screen = self.capture()
        if not turncontext.eligible(screen, step.text) or not snapshot_is_current(screen, self.reader):
            return None
        matches = [item for item in screen.elements if _candidate(item)
                   and turncontext.Anchor.capture(screen, item) == self.previous.anchor]
        if len(matches) != 1:
            return None

        lines = lines_for(clauses[0].deed, matches[0])
        return Pointed(lines, 1, True, screen) if lines else None

    def allows(self, action: Action, snapshot: Snapshot | None) -> bool:
        """Veto contradictory proposals without ever authorizing an effect."""
        if self.brain is None or not self.text:
            return False
        screen = snapshot if snapshot is not None else self.capture()
        if references.unresolved(action, screen, self.terms):
            return False

        items = [item for item in screen.elements if _candidate(item)]
        items.sort(key=lambda item: (item.id != action.target, not _named(self.text, item.label)))
        items = items[:MAXIMUM_LABELS]
        labels = [item.label.strip() for item in items]
        app = str(screen.app.get("name") or screen.app.get("bundle_id") or "")
        labels.extend([app[:MAXIMUM_LENGTH] or action.verb, _proposal(action)[:MAXIMUM_LENGTH]])
        try:
            scores = self.brain.similarities(self.text[:MAXIMUM_REQUEST], labels)
        except (RuntimeError, ValueError, OSError):
            return False
        if len(scores) != len(labels) or not all(math.isfinite(score) for score in scores):
            return False

        if snapshot is None and screen.binding and not snapshot_is_current(screen, self.reader):
            return False
        if self._conflict(action, items, scores):
            return False
        if self.can_remember and action.target is not None and turncontext.eligible(screen, self.text):
            selected = screen.get(action.target)
            if selected and _candidate(selected):
                self.anchor = turncontext.Anchor.capture(screen, selected)
        return True

    def _conflict(self, action: Action, items: list[Element], scores: list[float]) -> bool:
        if len(self.steps) != 1 or self.steps[0].intent in ("task", "goal", "recipe", "repeat"):
            return False
        if action.verb == "open_app" and self.destination and self.steps[0].status == BRAIN:
            if words(action.text or "") != words(self.destination):
                return True
        if not items or action.start is not None:
            return False
        if action.verb in ("open_app", "open_url") and self.destination:
            selected = scores[-1]
        elif action.target == items[0].id:
            selected = scores[0]
        else:
            return False

        best = max(range(len(items)), key=scores.__getitem__)
        return (scores[best] >= MINIMUM_CONFLICT and scores[best] - selected >= MINIMUM_LEAD
                and _named(self.text, items[best].label) and not self.steps[0].ordinal)

    def complete(self, report: LiveReport, router: Router, stopped: bool) -> None:
        """Advance conversation focus only after the action has completed."""
        previous, self.previous = self.previous, None
        if stopped or not self.can_remember:
            return
        if report.error or report.refused or report.misfires or not report.finished:
            return
        if not all(item["status"] in ("done", "noop") and not item.get("risk") for item in report.actions):
            return
        continuing = self.steps[0].reference and not self.steps[0].reference.source
        if self.steps[0].intent == "scroll" or continuing and report.actions:
            self.previous = previous
            return
        self.previous = turncontext.remember(report, self.steps, self.brain, router, self.anchor)
