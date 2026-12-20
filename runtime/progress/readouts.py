from __future__ import annotations

import re
from dataclasses import dataclass, replace
from decimal import Decimal

from .. import lang
from ..actions import Action
from ..longtask import signature
from ..snapshot import Snapshot

LABEL_VALUE = re.compile(r"([^:=：\n]+)[:=：]\s*([+−-]?\d+(?:[.,]\d+)?)\s*([^\d:=：\n]*)")
MAX_READING = 128
WORD = re.compile(r"\w+")


@dataclass(frozen=True)
class Readouts:
    context: int
    values: dict[int, int]
    named: frozenset[int]

    def _moving(self, after: Readouts | None) -> set[int] | None:
        if not after or self.context != after.context or self.values.keys() != after.values.keys():
            return None

        return {key for key, value in self.values.items() if after.values[key] != value}

    def target_unchanged(self, snapshot: Snapshot) -> bool:
        """Ignore changes confined to other readings when the request names a target."""
        if not self.named:
            return False

        moving = self._moving(_collect(snapshot, ""))
        return moving is not None and self.named.isdisjoint(moving)

    def ambiguous(self, after: Readouts | None) -> bool:
        """Check for partial numeric changes with no matching progress in the request."""
        moving = self._moving(after)
        if not moving:
            return False

        return not moving.issuperset(self.named or self.values.keys())


def _reading(text: str) -> tuple[str, str, int] | None:
    if len(text) > MAX_READING or not (match := LABEL_VALUE.fullmatch(text.strip())):
        return None

    label, number, unit = match.groups()
    if not any(letter.isalpha() for letter in label):
        return None

    value = Decimal(number.replace(",", ".").replace("−", "-"))
    return " ".join(WORD.findall(lang.fold(label))), unit, hash(value.as_integer_ratio())


def read(snapshot: Snapshot | None, action: Action, transcript: str) -> Readouts | None:
    """Fingerprint competing static readouts before a generic button press."""
    if not snapshot or len(snapshot.texts) < 2 or action.verb != "press" or action.target is None:
        return None

    button = snapshot.get(action.target)
    if not button or button.kind != "button" or button.secure or button.offscreen:
        return None

    return _collect(snapshot, transcript)


def _collect(snapshot: Snapshot, transcript: str) -> Readouts | None:
    values: dict[int, int] = {}
    names: dict[int, str] = {}
    remainder: list[str] = []
    for text in snapshot.texts:
        reading = _reading(text)
        if not reading:
            remainder.append(text)
            continue

        label, unit, value = reading
        key = hash((label, unit))
        if key in values and values[key] != value:
            return None

        values[key] = value
        names[key] = label

    if len(values) < 2:
        return None

    command = " " + " ".join(WORD.findall(lang.fold(transcript))) + " "
    named = frozenset(key for key, label in names.items() if f" {label} " in command)
    return Readouts(signature(replace(snapshot, texts=remainder)), values, named)


def question(code: str) -> str:
    """Ask for a target without repeating any information from the display."""
    selected = code if code in lang.available() else lang.fallbacks()[0]
    return str(lang.document(selected)["readout_question"])
