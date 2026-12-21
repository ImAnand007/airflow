from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass

from ..snapshot import Element
from .tokens import label_score, words

REPEAT_LIMIT = 2


def _always_rank(_element: Element) -> bool:
    return True


@dataclass(frozen=True)
class ElementChoice:
    is_protected: Callable[[Element], bool]
    commands: tuple[str, ...]
    capacity: int
    can_rank: Callable[[Element], bool] = _always_rank


@dataclass(frozen=True)
class Pool:
    positions: list[int]
    identities: dict[int, tuple[str, str]]
    target: int


def choose_elements(candidates: list[Element], choice: ElementChoice) -> list[Element]:
    """Keep protected elements and a stable, bounded mix of relevant and earliest elements."""
    if choice.capacity < 0:
        return list(candidates)

    protected = {position for position, element in enumerate(candidates) if choice.is_protected(element)}
    if len(protected) >= choice.capacity:
        return [candidates[position] for position in sorted(protected)[:choice.capacity]]

    pool = _pool(candidates, protected, choice)
    selected = _relevant_positions(candidates, pool, choice)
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


def _pool(candidates: list[Element], protected: set[int], choice: ElementChoice) -> Pool:
    positions = [position for position in range(len(candidates)) if position not in protected]
    identities = {position: _identity(candidates[position], position, choice.can_rank(candidates[position]))
                  for position in positions}
    counts = Counter(identities.values())
    allowed = sum(min(count, REPEAT_LIMIT) for count in counts.values())
    slots = max(0, choice.capacity - len(protected))
    return Pool(positions, identities, min(slots, allowed))


def _identity(element: Element, position: int, can_rank: bool) -> tuple[str, str]:
    if not can_rank:
        return element.kind, f"unranked:{position}"
    return element.kind, " ".join(words(element.label)) or element.label.strip()


def _relevant_positions(candidates: list[Element], pool: Pool, choice: ElementChoice) -> set[int]:
    cache: dict[str, float] = {}
    scored: list[tuple[int, float]] = []
    for position in pool.positions:
        element = candidates[position]
        if not choice.can_rank(element):
            continue
        score = label_score(element.label, choice.commands, cache)
        if score > 0.0:
            scored.append((position, score))
    scored.sort(key=lambda pair: (-pair[1], pair[0]))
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
