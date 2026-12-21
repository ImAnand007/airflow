from __future__ import annotations

from dataclasses import dataclass

from runtime.axtree import Element, Snapshot
from runtime.request import element_counts, screen_text, task_screen_text
from runtime.snapshot import Projection

APP_NAME = "Feed"
APP_BUNDLE = "com.example.feed"
WINDOW_TITLE = "Board"
REPEAT_COUNT = 300
REPEAT_LABEL = "Like"
REPEAT_TEXT = "No notifications"
REPEAT_TEXT_COUNT = 30
MENU_ID_BASE = 1000
MENU_COUNT = 45
MENU_SHORTCUT = "cmd+k"
SPARSE_INSERT_INDEX = 60
WINDOW_TARGET_ID = REPEAT_COUNT + 1
MENU_TARGET_ID = MENU_ID_BASE + MENU_COUNT + 1
SPARSE = "sparse"
FOCUSED = "focused"
SELECTED = "selected"
MENU = "menu"
LATE = "late"
VARIANTS = (SPARSE, FOCUSED, SELECTED, MENU, LATE)


@dataclass(frozen=True)
class RenderMeasurement:
    lines: int
    characters: int
    window_elements: int
    has_target: bool


@dataclass(frozen=True)
class ContextCase:
    variant: str
    query: str
    target_line: str
    compressed: RenderMeasurement
    uncompressed: RenderMeasurement


@dataclass(frozen=True)
class ContextSummary:
    cases: list[ContextCase]


def _base_elements() -> list[Element]:
    elements = [
        Element(index, "AXButton", "button", REPEAT_LABEL, in_web=True)
        for index in range(1, REPEAT_COUNT + 1)
    ]
    elements.extend(
        Element(MENU_ID_BASE + index, "AXMenuItem", "menu", f"Workspace > Command {index}",
                shortcut=MENU_SHORTCUT)
        for index in range(1, MENU_COUNT + 1)
    )

    return elements


def _snapshot(elements: list[Element]) -> Snapshot:
    return Snapshot(
        app={"name": APP_NAME, "bundle_id": APP_BUNDLE},
        window=WINDOW_TITLE,
        elements=elements,
        texts=[REPEAT_TEXT] * REPEAT_TEXT_COUNT,
    )


def _case_inputs(variant: str) -> tuple[Snapshot, str, str]:
    if variant == SPARSE:
        target = Element(WINDOW_TARGET_ID, "AXButton", "button", "Download invoice", in_web=True)
        elements = _base_elements()
        elements.insert(SPARSE_INSERT_INDEX, target)
        return _snapshot(elements), "download the invoice", target.line(values=True)

    if variant == FOCUSED:
        target = Element(WINDOW_TARGET_ID, "AXTextField", "textfield", "Search query",
                         focused=True, in_web=True)
        return _snapshot([*_base_elements(), target]), "search the page", target.line(values=True)

    if variant == SELECTED:
        target = Element(WINDOW_TARGET_ID, "AXRow", "row", "Draft", selected=True, in_web=True)
        return _snapshot([*_base_elements(), target]), "rename the draft", target.line(values=True)

    if variant == MENU:
        target = Element(MENU_TARGET_ID, "AXMenuItem", "menu", "Workspace > Export budget report",
                         shortcut="cmd+b")
        return _snapshot([*_base_elements(), target]), "export the budget report", target.line()

    if variant == LATE:
        target = Element(WINDOW_TARGET_ID, "AXButton", "button", "Archive release", in_web=True)
        return _snapshot([*_base_elements(), target]), "archive the release", target.line(values=True)

    raise ValueError(f"unknown context variant: {variant!r}")


def _measurement(screen: str, window_elements: int, target_line: str) -> RenderMeasurement:
    lines = screen.splitlines()

    return RenderMeasurement(len(lines), len(screen), window_elements, target_line in lines)


def _measure_case(variant: str) -> ContextCase:
    snapshot, query, target_line = _case_inputs(variant)
    compressed_screen = task_screen_text(snapshot, private=False, values=True, pictured=None, transcript=query)
    uncompressed_screen = screen_text(snapshot, private=False, values=True)
    sent_window_elements, _ = element_counts(snapshot, private=False, pictured=None, transcript=query, values=True)
    projection = Projection(private=False, values=True).for_snapshot(snapshot)
    uncompressed_window_elements = len(projection.window(snapshot.elements))

    return ContextCase(
        variant=variant,
        query=query,
        target_line=target_line,
        compressed=_measurement(compressed_screen, sent_window_elements, target_line),
        uncompressed=_measurement(uncompressed_screen, uncompressed_window_elements, target_line),
    )


def run_benchmark() -> ContextSummary:
    """Run every planner context scenario and return the measured rendering counts."""
    return ContextSummary(cases=[_measure_case(variant) for variant in VARIANTS])
