from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from enum import Enum, auto
from functools import lru_cache
from pathlib import Path

import yaml

from ..actions import Action
from ..lang import ROOT, available, document, fold
from ..quoted import find_spans, is_inside
from ..rows import ListTraversal, RowChange, is_forward_scroll, list_rows
from ..snapshot import Snapshot
from .controls import (ControlExpectation, ControlKind, ControlRules, ControlVerdict, compile_control_rules,
                       inspect_control, normalize as _normalize, parse_control, shows_control)
from .navigation import is_destination, is_forward_action, navigation_languages, quotation_source


class Outcome(Enum):
    REACHED = auto()
    PENDING = auto()
    UNKNOWN = auto()


_CONTROL_OUTCOMES = {
    ControlVerdict.REACHED: Outcome.REACHED,
    ControlVerdict.PENDING: Outcome.PENDING,
    ControlVerdict.UNKNOWN: Outcome.UNKNOWN,
}


@dataclass(frozen=True)
class Goal:
    target: str
    readings: tuple[re.Pattern[str], ...]
    traverses_list: bool = False
    ends_at_list_end: bool = False
    traversal: ListTraversal = field(default_factory=ListTraversal, compare=False)
    control: ControlExpectation | None = None
    counter: bool = False
    document_scroll: bool = False

    @property
    def may_name_a_place(self) -> bool:
        """Whether what looks like a control may be the place to choose in: an app, a site or a page."""
        return self.control is not None and self.control.kind is ControlKind.OPTION

    @property
    def is_text(self) -> bool:
        """Whether it is met by words on the screen and not by a number, a control or the end of a list."""
        return self.control is None and not self.readings and not self.ends_at_list_end

    def when_shown(self, snapshot: Snapshot) -> Goal | None:
        """This goal once the control it may be about is on the screen, or None."""
        return self if self.control is not None and shows_control(snapshot, self.control) else None

    def document_view(self, snapshot: Snapshot) -> Snapshot:
        """Measure scroll progress on prose, preserving an explicitly requested numeric label."""
        # Element names may end mid-word. The local traversal reads complete document words separately.
        words = map(_normalize, snapshot.document_texts())
        labels = [text for text in words if any(map(str.isalpha, text)) or text == self.target]
        return replace(snapshot, elements=[], texts=labels, excluded_texts=frozenset(), window="")

    def inspect(self, snapshot: Snapshot, action: Action | None = None) -> Outcome:
        """Check only visible evidence, excluding fields, menus and browser chrome."""
        if self.control is not None:
            return _CONTROL_OUTCOMES[inspect_control(snapshot, self.control)]

        if self.counter:
            return self.counter_result(snapshot)[0]

        labels = _labels(snapshot)
        if self.ends_at_list_end:
            return self._list_end(snapshot, labels, action)
        if self.traverses_list:
            return self._row_target(snapshot, labels, action)
        if not self.readings:
            return self._text(labels, action)

        numbers = self._numbers(labels)
        if self.target in numbers:
            return Outcome.REACHED

        return Outcome.PENDING if numbers else Outcome.UNKNOWN

    def _numbers(self, labels: list[str]) -> set[str]:
        return {
            match["number"] for label in labels for reading in self.readings if (match := reading.fullmatch(label))
        }

    def counter_result(self, snapshot: Snapshot) -> tuple[Outcome, int | None]:
        """Require one distinct reading and return its local fingerprint for tracking."""
        numbers = self._numbers(_labels(snapshot))
        if len(numbers) != 1:
            return Outcome.UNKNOWN, None

        value = numbers.pop()
        outcome = Outcome.REACHED if value == self.target else Outcome.PENDING
        return outcome, hash(value)

    def _text(self, labels: list[str], action: Action | None) -> Outcome:
        if not labels:
            return Outcome.UNKNOWN

        phrase = rf"(?<!\w){re.escape(self.target)}(?!\w)"
        if any(re.search(phrase, label) for label in labels):
            return Outcome.REACHED

        if self.document_scroll:
            change = self.traversal.observe(labels, is_forward_scroll(action))
            if change in {RowChange.ENDED, RowChange.STALLED}:
                return Outcome.UNKNOWN

        return Outcome.PENDING

    def _row_target(self, snapshot: Snapshot, labels: list[str], action: Action | None) -> Outcome:
        """A row goal is satisfied only by a row: a heading, a field or the search box is not one."""
        rows = [_normalize(label) for label in list_rows(snapshot)]
        phrase = rf"(?<!\w){re.escape(self.target)}(?!\w)"
        if any(re.search(phrase, row) for row in rows):
            return Outcome.REACHED
        if self._list_change(snapshot, action) in {RowChange.ENDED, RowChange.STALLED}:
            return Outcome.UNKNOWN

        return Outcome.PENDING if labels else Outcome.UNKNOWN

    def _list_end(self, snapshot: Snapshot, labels: list[str], action: Action | None) -> Outcome:
        change = self._list_change(snapshot, action)
        if change == RowChange.ENDED:
            return Outcome.REACHED
        if change == RowChange.STALLED:
            return Outcome.UNKNOWN

        return Outcome.PENDING if labels else Outcome.UNKNOWN

    def _list_change(self, snapshot: Snapshot, action: Action | None) -> RowChange:
        return self.traversal.observe(list_rows(snapshot), is_forward_scroll(action))


def _labels(snapshot: Snapshot) -> list[str]:
    labels = snapshot.document_texts()
    for element in snapshot.elements:
        if element.secure or element.offscreen or element.region in {"banner", "navigation", "search"}:
            continue

        if element.kind in {"row", "cell", "text", "statictext"} or element.seen:
            labels.append(element.label)

    return [_normalize(label) for label in labels if label.strip()]


@dataclass(frozen=True)
class Rule:
    command: re.Pattern[str]
    readings: tuple[re.Pattern[str], ...] = ()
    counter: bool = False


def _patterns(pack: dict[str, object], key: str) -> tuple[re.Pattern[str], ...]:
    return tuple(re.compile(pattern + "$") for pattern in pack.get(key) or ())


def _templates(phrases: list[str]) -> tuple[re.Pattern[str], ...]:
    patterns = []
    for phrase in phrases:
        literal = re.escape(_normalize(phrase))
        literal = literal.replace(re.escape("{text}"), "(?P<text>.+?)")
        literal = literal.replace(re.escape("{number}"), r"(?P<number>\d+)")
        patterns.append(re.compile(r"\b" + literal + "$"))

    return tuple(patterns)


@lru_cache(maxsize=1)
def _rules() -> tuple[dict[str, tuple[Rule, ...]], tuple[re.Pattern[str], ...],
                      dict[str, tuple[re.Pattern[str], ...]], dict[str, tuple[re.Pattern[str], ...]],
                      dict[str, ControlRules]]:
    with (Path(ROOT) / "data" / "goals.yaml").open(encoding="utf-8") as stream:
        packs = yaml.safe_load(stream)

    translated = {code: terms for code in available() if (terms := document(code).get("visible_goals"))}
    labels = {re.escape(_normalize(label)) for terms in translated.values() for label in terms["label"]}
    counters = tuple(re.compile(pack["counter_label"]) for pack in packs.values())
    if labels:
        counters += (re.compile(r"(?:" + "|".join(sorted(labels)) + r")\s*[:=]?\s*(?P<number>\d+)"),)
    numbers = tuple(re.compile(pack["number_label"]) for pack in packs.values())
    rules = {language: (
        Rule(re.compile(pack["counter"] + "$"), counters, counter=True),
        Rule(re.compile(pack["number"] + "$"), numbers),
        *(Rule(re.compile(pattern + "$")) for pattern in pack["text"]),
    ) for language, pack in packs.items()}
    endings = {language: _patterns(pack, "list_end") for language, pack in packs.items()}
    row_targets = {language: _patterns(pack, "list_row") for language, pack in packs.items()}
    controls = {language: compile_control_rules(pack) for language, pack in packs.items()}
    for code, terms in translated.items():
        rules[code] = (
            *(Rule(pattern, counters, counter=True) for pattern in _templates(terms["counter"])),
            *(Rule(pattern) for pattern in _templates(terms["text"])),
        )
        endings[code] = _templates(terms["list_end"])
        row_targets[code] = _templates(terms["list_row"])

    return (rules, tuple(re.compile(pack["rejection"]) for pack in packs.values()), endings,
            row_targets, controls)


def is_rejected(snapshot: Snapshot) -> bool:
    """Recognize explicit rejection messages without quoting page content."""
    rejections = _rules()[1]
    return any(pattern.fullmatch(label) for label in _labels(snapshot) for pattern in rejections)


def _terminal_match(pattern: re.Pattern[str], command: str, lang: str, direct: bool = False) -> re.Match[str] | None:
    match = pattern.search(command)
    if match is None or not match.start():
        return None
    if is_inside(find_spans(quotation_source(command, lang)), match.start(), match.start() + 1):
        return None

    if direct and not is_forward_action(command[:match.start()], lang):
        return None

    return match


def _list_goal(command: str, lang: str, direct: bool = False) -> Goal | None:
    if lang in navigation_languages(command):
        return Goal("", (), ends_at_list_end=True)

    _, _, endings, row_targets, _ = _rules()
    for pattern in endings.get(lang, ()):
        if _terminal_match(pattern, command, lang, direct):
            return Goal("", (), ends_at_list_end=True)

    for pattern in row_targets.get(lang, ()):
        if match := _terminal_match(pattern, command, lang, direct):
            target = _normalize(match.group(1))
            if target:
                return Goal(target, (), traverses_list=True)

    return None


def parse_goal(transcript: str, lang: str) -> Goal | None:
    """Read a terminal, visible goal without confusing it with a spoken stop request."""
    command = " ".join(fold(transcript).split()).strip(" .?!¡¿")
    rules, _, _, _, controls = _rules()
    control_rules = controls.get(lang)
    if control_rules is not None:
        control = parse_control(command, control_rules)
        if control is not None:
            return Goal(control.name, (), control=control)

    goal = _list_goal(command, lang)
    if goal is not None:
        return goal

    for rule in rules.get(lang, ()):
        if match := _terminal_match(rule.command, command, lang):
            target = _normalize(match.group(1))
            if target:
                return Goal(target, rule.readings, counter=rule.counter)

    return None


def direct_list_goal(transcript: str, lang: str) -> Goal | None:
    """Require the entire request to describe a forward scroll and its destination."""
    command = " ".join(fold(transcript).split()).strip(" .?!¡¿")
    return _list_goal(command, lang, direct=True)


def direct_scroll_goal(transcript: str, lang: str) -> Goal | None:
    """Select a local scroll only when the entire request and its stopping condition are known."""
    if len(transcript.splitlines()) > 1:
        return None

    goal = direct_list_goal(transcript, lang)
    if goal is not None:
        return goal if goal.ends_at_list_end or is_destination(goal.target, lang) else None

    command = " ".join(fold(transcript).split()).strip(" .?!¡¿")
    rules, _, _, _, _ = _rules()
    for rule in rules.get(lang, ()):
        match = _terminal_match(rule.command, command, lang)
        if not match:
            continue
        if rule.readings:
            return None

        target = _normalize(match.group(1))
        if is_forward_action(command[:match.start()], lang, page=True) and is_destination(target, lang):
            return Goal(target, (), document_scroll=True)

    return None
