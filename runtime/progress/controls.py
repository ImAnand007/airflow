from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal
from enum import Enum, auto

from ..snapshot import Element, Snapshot
from ..controls import CHOICE_ROLES, short_kind
from ..lang import fold

SLIDER_KIND = "slider"
SECURE_KIND = "securefield"
OPTION_KINDS = frozenset({*(short_kind(role) or "" for role in CHOICE_ROLES), "combobox"})
CHROME_REGIONS = frozenset({"banner", "navigation", "search"})
NUMBER_PATTERN = re.compile(r"-?\d+(?:\.\d+)?")


class ControlKind(Enum):
    SLIDER = auto()
    OPTION = auto()


class ControlVerdict(Enum):
    REACHED = auto()
    PENDING = auto()
    UNKNOWN = auto()


@dataclass(frozen=True)
class ControlExpectation:
    kind: ControlKind
    name: str
    expected: str


@dataclass(frozen=True)
class ControlRules:
    slider: tuple[re.Pattern[str], ...]
    option: tuple[re.Pattern[str], ...]
    option_rejection: re.Pattern[str] | None
    command_rejection: re.Pattern[str] | None


def normalize(text: str) -> str:
    """Fold case and accents, collapse spaces and drop edge punctuation."""
    return " ".join(fold(text).split()).strip(" .?!¡¿“”‘’«»\"'")


def compile_control_rules(pack: dict[str, object]) -> ControlRules:
    """Compile the language pack's standalone control goal patterns."""
    controls = pack.get("controls")
    if not isinstance(controls, dict):
        return ControlRules((), (), None, None)

    option_rejection = controls.get("option_rejection")
    command_rejection = controls.get("command_rejection")

    return ControlRules(
        _compile_many(controls.get("slider")),
        _compile_many(controls.get("option")),
        re.compile(option_rejection) if isinstance(option_rejection, str) else None,
        re.compile(command_rejection) if isinstance(command_rejection, str) else None,
    )


def _compile_many(value: object) -> tuple[re.Pattern[str], ...]:
    if not isinstance(value, list):
        return ()

    return tuple(re.compile(pattern) for pattern in value if isinstance(pattern, str))


def parse_control(command: str, rules: ControlRules) -> ControlExpectation | None:
    """Read one standalone named slider or select-only option command."""
    if rules.command_rejection is not None and rules.command_rejection.search(command):
        return None

    for pattern in rules.slider:
        match = pattern.fullmatch(command)
        if match is not None and (name := normalize(match["control"])):
            return ControlExpectation(ControlKind.SLIDER, name, match["number"])

    for pattern in rules.option:
        match = pattern.fullmatch(command)
        if match is None:
            continue

        option = normalize(match["option"])
        if option:
            return _option_expectation(normalize(match["control"]), option, rules)

    return None


def _option_expectation(control: str, option: str, rules: ControlRules) -> ControlExpectation | None:
    if not control:
        return None
    if rules.option_rejection is not None and rules.option_rejection.search(control):
        return None

    return ControlExpectation(ControlKind.OPTION, control, option)


def inspect_control(snapshot: Snapshot, expectation: ControlExpectation) -> ControlVerdict:
    """Check whether the unique visible named control shows the requested state."""
    matching = [element for element in snapshot.elements if normalize(element.label) == expectation.name]
    if any(element.secure or element.kind == SECURE_KIND for element in matching):
        return ControlVerdict.UNKNOWN

    candidates = [element for element in matching if _is_candidate(element, expectation.kind)]
    if not candidates:
        return ControlVerdict.PENDING
    if len(candidates) > 1:
        return ControlVerdict.UNKNOWN

    return _check_value(candidates[0].value, expectation)


def shows_control(snapshot: Snapshot, expectation: ControlExpectation) -> bool:
    """Whether the screen has a control of the kind and with the name the request may be about."""
    return any(_is_candidate(element, expectation.kind) and normalize(element.label) == expectation.name
               for element in snapshot.elements)


def _is_candidate(element: Element, kind: ControlKind) -> bool:
    if element.offscreen or element.region in CHROME_REGIONS:
        return False
    if kind is ControlKind.SLIDER:
        return element.kind == SLIDER_KIND

    return element.kind in OPTION_KINDS


def _check_value(shown: str, expectation: ControlExpectation) -> ControlVerdict:
    if expectation.kind is ControlKind.SLIDER:
        return _check_number(shown, expectation.expected)

    return _check_option(shown, expectation.expected)


def _check_number(shown: str, expected: str) -> ControlVerdict:
    compact = shown.strip()
    if not NUMBER_PATTERN.fullmatch(compact):
        return ControlVerdict.UNKNOWN

    return ControlVerdict.REACHED if Decimal(compact) == Decimal(expected) else ControlVerdict.PENDING


def _check_option(shown: str, expected: str) -> ControlVerdict:
    actual = normalize(shown)
    if not actual:
        return ControlVerdict.UNKNOWN

    return ControlVerdict.REACHED if actual == normalize(expected) else ControlVerdict.PENDING
