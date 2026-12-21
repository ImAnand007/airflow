from __future__ import annotations

import re
from dataclasses import replace

from ..actions import Action
from ..loops import requested_key_repetitions
from ..longtask import MAX_REPEATS
from ..session_types import Report
from ..snapshot import Element, Snapshot
from ..widget import is_stateful

TIME_TOKEN = "<time>"
TIME_PATTERN = re.compile(
    r"(?<![\d:])(?:"
    r"(?:0[1-9]|1\d|2[0-3]):[0-5]\d:[0-5]\d(?:[.,]\d+)?(?:\s*[ap]\.?m\.?)?"
    r"|(?:1[0-2]|[1-9]):[0-5]\d(?::[0-5]\d(?:[.,]\d+)?)?\s*[ap]\.?m\.?"
    r")(?![\d:])",
    re.IGNORECASE,
)
EDITABLE_KINDS = frozenset({"textfield", "textarea", "searchfield", "combobox", "datefield"})


def calm(snapshot: Snapshot) -> Snapshot:
    """Replace clock readings with seconds so incidental ticks do not pose as screen changes."""
    texts = [_calm_text(text) for text in snapshot.texts]
    elements = [_calm_element(element) for element in snapshot.elements]
    if texts == snapshot.texts and all(adjusted is original for adjusted, original in zip(elements, snapshot.elements)):
        return snapshot

    return replace(snapshot, texts=texts, elements=elements)


def _calm_text(text: str) -> str:
    return TIME_PATTERN.sub(TIME_TOKEN, text)


def _calm_element(element: Element) -> Element:
    label = _calm_text(element.label)
    value = element.value if is_stateful(element.kind) or element.kind in EDITABLE_KINDS else _calm_text(element.value)
    if label == element.label and value == element.value:
        return element

    return replace(element, label=label, value=value)


def is_requested_repeat(attempts: list[tuple[int, int]], action: Action, report: Report) -> bool:
    """Whether a repeated key is still inside an explicitly requested repetition count."""
    if action.verb != "key" or not attempts:
        return False

    asked = requested_key_repetitions(action, report)
    if asked <= 0:
        return False

    operation = attempts[-1][0]
    recent = attempts[-MAX_REPEATS:]
    if any(prior != operation for prior, _ in recent):
        return False
    if sum(1 for prior, _ in attempts if prior == operation) > asked:
        return False

    return _trailing_repeats(attempts, operation) <= asked


def _trailing_repeats(attempts: list[tuple[int, int]], operation: int) -> int:
    count = 0
    for prior, _ in reversed(attempts):
        if prior != operation:
            break
        count += 1

    return count
