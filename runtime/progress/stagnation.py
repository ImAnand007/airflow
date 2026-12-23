from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import replace

from ..actions import Action
from ..loops import requested_key_repetitions
from ..longtask import MAX_REPEATS
from ..session_types import Report
from ..snapshot import Element, Snapshot
from ..widget import is_stateful

TIME_TOKEN = "<time>"
CLOCK_TOKEN = "<clock>"     # one that shows its seconds: it is redrawn all the time, and some reads miss it
TIME_PATTERN = re.compile(
    r"(?<![\d:])(?:"
    r"(?:0[1-9]|1\d|2[0-3]):[0-5]\d:[0-5]\d(?:[.,]\d+)?(?:\s*[ap]\.?m\.?)?"
    r"|(?:1[0-2]|[1-9]):[0-5]\d(?::[0-5]\d(?:[.,]\d+)?)?\s*[ap]\.?m\.?"
    r")(?![\d:])",
    re.IGNORECASE,
)
SECONDS = re.compile(r":\d+:")
EDITABLE_KINDS = frozenset({"textfield", "textarea", "searchfield", "combobox", "datefield"})


def calm(snapshot: Snapshot) -> Snapshot:
    """Replace clock readings with seconds so incidental ticks do not pose as screen changes."""
    texts = [_calm_text(text) for text in snapshot.texts]
    elements = [_calm_element(element) for element in snapshot.elements]
    if texts == snapshot.texts and all(adjusted is original for adjusted, original in zip(elements, snapshot.elements)):
        return snapshot

    return replace(snapshot, texts=texts, elements=elements)


def is_only_a_clock(text: str) -> bool:
    """Whether a calmed text is a clock that shows its seconds and nothing else."""
    return text.strip(" .") == CLOCK_TOKEN


def holds_a_time(text: str) -> bool:
    """Whether a calmed text shows the time of a clock."""
    return TIME_TOKEN in text or CLOCK_TOKEN in text


def news(before: Snapshot, after: Snapshot) -> list[str]:
    """The texts of the later read that the earlier one does not have, where what a clock shows is none."""
    return unknown_texts(after.texts, before.texts)


def unknown_texts(texts: Iterable[str], known: Iterable[str]) -> list[str]:
    """The texts that are not among the known ones, where what a clock shows is none."""
    calmed = set(map(_calm_ticking_text, known))

    return [text for text in texts
            if (told := _calm_ticking_text(text)) not in calmed and not is_only_a_clock(told)]


def _calm_text(text: str) -> str:
    return TIME_PATTERN.sub(lambda time: CLOCK_TOKEN if SECONDS.search(time[0]) else TIME_TOKEN, text)


def _calm_ticking_text(text: str) -> str:
    calmed = _calm_text(text)

    return calmed if CLOCK_TOKEN in calmed else text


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
