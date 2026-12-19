from __future__ import annotations

from ..snapshot import Element, Snapshot
from ..pointer import PointerSample
from .limits import MARGIN_WEIGHT, MINIMUM_DWELL_IN_SECONDS
from .schema import Dwelled, Span, Window


def _holds(element: Element, x: float, y: float) -> bool:
    if not element.frame or len(element.frame) < 4:
        return False
    left, top, width, height = (float(value) for value in element.frame[:4])
    return width > 0 and height > 0 and left <= x <= left + width and top <= y <= top + height


def _area(element: Element) -> float:
    return float(element.frame[2]) * float(element.frame[3])


def element_at(snapshot: Snapshot, x: float, y: float) -> Element | None:
    """The smallest enabled element on screen whose frame holds the point; None over nothing
    that can be acted on."""
    holding = [element for element in snapshot.elements
               if element.enabled and not element.offscreen and _holds(element, x, y)]
    return min(holding, key=_area, default=None)


def _overlap(start: float, end: float, span: Span) -> float:
    return max(0.0, min(end, span.end_in_seconds) - max(start, span.start_in_seconds))


def _weighted_seconds(start: float, end: float, window: Window) -> float:
    """Seconds of [start, end] inside the window: in full while the word was said, at
    MARGIN_WEIGHT just before and after it."""
    around, said = _overlap(start, end, window.around), _overlap(start, end, window.word)
    return said + MARGIN_WEIGHT * (around - said)


def _dwell_by_element(samples: list[PointerSample], window: Window,
                      snapshot: Snapshot) -> dict[int, tuple[Element, float, PointerSample, float]]:
    """How long the pointer stayed on each element inside the window, with the position it stayed
    at longest on it and for how long. Each position holds until the next one, and the last until
    the window ends."""
    dwell: dict[int, tuple[Element, float, PointerSample, float]] = {}
    under: dict[tuple[float, float], Element | None] = {}
    ends = [sample.time_in_seconds for sample in samples[1:]] + [window.around.end_in_seconds]
    for sample, until in zip(samples, ends):
        point = (sample.x, sample.y)
        if point not in under:
            under[point] = element_at(snapshot, sample.x, sample.y)
        element = under[point]
        if element is None:
            continue
        seconds = _weighted_seconds(sample.time_in_seconds, until, window)
        _, total, longest, longest_seconds = dwell.get(element.id, (element, 0.0, sample, -1.0))
        if seconds > longest_seconds:
            longest, longest_seconds = sample, seconds
        dwell[element.id] = (element, total + seconds, longest, longest_seconds)
    return dwell


def dwelled_element(samples: list[PointerSample], window: Window, snapshot: Snapshot) -> Dwelled | None:
    """The element the pointer stayed on longest while the word was said, when it stayed there
    at least MINIMUM_DWELL_IN_SECONDS, and where on it the pointer stayed longest. A pointer that
    only crossed things, or rested on nothing that can be acted on, points at nothing."""
    dwell = _dwell_by_element(samples, window, snapshot)
    longest = max(dwell.values(), key=lambda entry: entry[1], default=None)
    if longest is None or longest[1] < MINIMUM_DWELL_IN_SECONDS:
        return None

    element, _, position, _ = longest
    return Dwelled(element, position.x, position.y)
