from __future__ import annotations

import time
from dataclasses import dataclass
from urllib.parse import parse_qsl, urlsplit

from . import contextanswer, lang, privacy, references
from .actions import parse_line
from .fast import Router, Step
from .grounding import words
from .live_types import LiveReport
from .snapshot import Element, Snapshot

MAXIMUM_AGE = 30 * 60
MAXIMUM_CONTROL_AGE = 300
MAXIMUM_SOURCE_WORDS = 24


@dataclass(frozen=True)
class Anchor:
    location: int
    control: int

    @classmethod
    def capture(cls, screen: Snapshot, item: Element) -> Anchor | None:
        """Keep only process-local identities, never an element id or page text."""
        if not screen.binding or not item.label or item.handle is None:
            return None
        try:
            location = hash((screen.app.get("pid"), screen.app.get("bundle_id"), screen.binding))
            identity = hash((item.role, item.kind, item.label, item.region, item.href, item.handle))
        except TypeError:
            return None
        return cls(location, identity)


@dataclass(frozen=True)
class Focus:
    at: float
    topic: str = ""
    anchor: Anchor | None = None

    def current(self) -> bool:
        """Limit the lifetime of an implicit reference."""
        return time.monotonic() - self.at < MAXIMUM_CONTROL_AGE


def eligible(screen: Snapshot, text: str) -> bool:
    """Never carry private or potentially sensitive context to another turn."""
    return (screen.binding is not None and contextanswer._is_safe_snapshot(screen)
            and not privacy.has_sensitive_content(screen) and not privacy.is_sensitive_text(text)
            and not references.UNSAFE_SOURCE.search(text) and len(text) <= references.MAX_REQUEST_LENGTH)


def search_topic(report: LiveReport) -> str:
    """Recover only a literal topic spoken by the user and successfully searched."""
    if len(report.actions) != 1 or report.actions[0]["status"] != "done":
        return ""
    action = parse_line(report.actions[0]["line"])
    if not action or action.verb != "open_url" or not action.text or privacy.is_private(action.text, None):
        return ""
    try:
        query = parse_qsl(urlsplit(action.text).query, max_num_fields=32)
    except ValueError:
        return ""
    if len(query) != 1:
        return ""

    topic = query[0][1]
    if not topic or not all(character.isalnum() or character == " " for character in topic):
        return ""
    if f" {lang.fold(topic)} " not in f" {words(report.transcript)} ":
        return ""
    if len(topic.split()) > references.MAX_SUBJECT_WORDS or sum(map(str.isdigit, topic)) > references.MAX_DIGITS:
        return ""

    return "" if references.unquoted(topic, report.lang) else topic


def spoken_topic(report: LiveReport, router: Router, brain: object) -> str:
    """Extract a short noun phrase from a read-only exchange, never from the assistant's reply."""
    text, code = report.transcript, report.lang
    if any(item["line"].split()[0] not in ("read", "answer", "done", "wait") for item in report.actions):
        return ""
    if "?" in text or router.task_like(text, code) or router.point_shape(text, code):
        return ""

    pack = router.pack(code)
    clauses = router.clauses(text, code)
    if len(clauses) != 1 or clauses[0][0] != "none":
        return ""
    _, _, tokens, source, _ = clauses[0]
    if not 2 < len(source) <= MAXIMUM_SOURCE_WORDS or not references._usable(pack, source, text):
        return ""
    if not pack.articles.intersection(tokens) or any(
        pack.verb_index.starts_within(tokens, index, len(tokens)) for index in range(len(tokens))
    ):
        return ""

    topic = references.extract(brain, text, tuple(source), code)
    if not topic or tokens[-len(topic.split()) - 1] not in pack.articles:
        return ""
    return "" if references.unquoted(topic, code) else topic


def remember(report: LiveReport, steps: list[Step], brain: object, router: Router, anchor: Anchor | None) -> Focus | None:
    """Only completed, single-purpose exchanges can supply implicit arguments."""
    topic = ""
    if steps[0].reference or steps[0].intent in ("search", "play"):
        topic = search_topic(report)
    elif steps[0].intent == "none" and anchor is None:
        topic = spoken_topic(report, router, brain)

    return Focus(time.monotonic(), topic, anchor) if topic or anchor else None
