from __future__ import annotations

from dataclasses import dataclass

from ..longtask import MAX_REPEATS

CYCLE = "The last {width} action(s) repeated {count} times in a cycle. Choose another approach."


@dataclass(frozen=True)
class Cycle:
    halts: bool
    width: int | None


def repeated_cycle(attempts: list[tuple[int, int]], fingerprint: int, repeated_without_effect: bool) -> Cycle:
    """Classify the recent attempts as a fresh, warned about or halting cycle.

    Args:
        attempts: The operation and screen fingerprint of each recent step.
        fingerprint: The screen fingerprint of the state about to be acted on again.
        repeated_without_effect: Whether the same operation ran with no change on screen.

    Returns:
        Whether the loop must stop, and the width of the cycle, None when there is none.
    """
    if repeated_without_effect and len(attempts) >= MAX_REPEATS:
        if all(operation == attempts[-1][0] for operation, _ in attempts[-MAX_REPEATS:]):
            return Cycle(halts=True, width=1)

    shortest = None
    for width in range(1, len(attempts) // 2 + 1):
        if attempts[-width][1] != fingerprint:
            continue

        period = attempts[-width:]
        if attempts[-width * 2:] != period * 2:
            continue
        if attempts[-width * MAX_REPEATS:] == period * MAX_REPEATS:
            return Cycle(halts=True, width=width)

        shortest = shortest or width

    return Cycle(halts=False, width=shortest)
