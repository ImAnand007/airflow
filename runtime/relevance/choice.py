from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass

from ..snapshot import Element
from .tokens import label_score, words

REPEAT_LIMIT = 2


@dataclass(frozen=True)
class ElementChoice:
    is_protected: Callable[[Element], bool]
    commands: tuple[str, ...]
    capacity: int


@dataclass(frozen=True)
class Pool:
    positions: list[int]
    identities: dict[int, tuple[str, str]]
    target: int


def choose_elements(candidates: list[Element], choice: ElementChoice) -> list[Element]:
    """Keep protected elements and a stable, bounded mix of relevant and earliest elements."""
    protected = {position for position, element in enumerate(candidates) if choice.is_protected(element)}
    pool = _pool(candidates, protected, choice.capacity)
    selected = _relevant_positions(candidates, pool, choice.commands)
    _fill_positions(pool, selected)
    return [candidates[position] for position in range(len(candidates))
            if position in protected or position in selected]


def choose_texts(candidates: list[str], commands: tuple[str, ...], capacity: int) -> list[str]:
    """Keep bounded visible texts in order, prioritizing command overlap over earlier lines."""
    if capacity < 0:
        return candidates

    target = min(capacity, len(candidates))
    cache: dict[str, float] = {}
    scored = [(position, label_score(text, commands, cache)) for position, text in enumerate(candidates)]
    scored = sorted(((position, score) for position, score in scored if score > 0.0),
                    key=lambda pair: (-pair[1], pair[0]))
    selected = {position for position, _ in scored[:target]}
    for position in range(len(candidates)):
        if len(selected) >= target:
            break
        selected.add(position)
    return [text for position, text in enumerate(candidates) if position in selected]


def _pool(candidates: list[Element], protected: set[int], capacity: int) -> Pool:
    positions = [position for position in range(len(candidates)) if position not in protected]
    identities = {position: _identity(candidates[position]) for position in positions}
    counts = Counter(identities.values())
    allowed = sum(min(count, REPEAT_LIMIT) for count in counts.values())
    slots = len(positions) if capacity < 0 else max(0, capacity - len(protected))
    return Pool(positions, identities, min(slots, allowed))


def _identity(element: Element) -> tuple[str, str]:
    return element.kind, " ".join(words(element.label))


def _relevant_positions(candidates: list[Element], pool: Pool, commands: tuple[str, ...]) -> set[int]:
    cache: dict[str, float] = {}
    scored = [(position, label_score(candidates[position].label, commands, cache)) for position in pool.positions]
    scored = sorted(((position, score) for position, score in scored if score > 0.0),
                    key=lambda pair: (-pair[1], pair[0]))
    selected: set[int] = set()
    counts: Counter[tuple[str, str]] = Counter()
    for position, _ in scored:
        if len(selected) >= pool.target:
            break
        identity = pool.identities[position]
        if counts[identity] >= REPEAT_LIMIT:
            continue
        selected.add(position)
        counts[identity] += 1
    return selected


def _fill_positions(pool: Pool, selected: set[int]) -> None:
    counts: Counter[tuple[str, str]] = Counter(pool.identities[position] for position in selected)
    for position in pool.positions:
        if len(selected) >= pool.target:
            return
        if position in selected:
            continue
        identity = pool.identities[position]
        if counts[identity] >= REPEAT_LIMIT:
            continue
        selected.add(position)
        counts[identity] += 1
