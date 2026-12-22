from __future__ import annotations

from dataclasses import dataclass, replace

from ..snapshot import Element, Projection, Snapshot
from .select import (
    count_window_elements,
    eligible_menu_elements,
    eligible_window_elements,
    select_menu_elements,
    select_texts,
    select_window_elements,
)

LARGE_VIEW_THRESHOLD = 60


@dataclass(frozen=True)
class Selection:
    elements: list[Element]
    texts: list[str]
    menu: list[Element]


def select_screen(snapshot: Snapshot, projection: Projection, transcript: str = "") -> Selection:
    """The window elements, texts and menus a large planner read keeps for this command."""
    elements = select_window_elements(snapshot, projection, transcript)

    return Selection(
        elements,
        select_texts(replace(snapshot, texts=projection.unsaid(snapshot.texts, elements)), projection, transcript),
        select_menu_elements(snapshot, projection, transcript),
    )


def is_large(snapshot: Snapshot, projection: Projection) -> bool:
    """Whether a screen is large enough for task-conditioned relevance compression."""
    windows = len(eligible_window_elements(snapshot, projection))
    menus = len(eligible_menu_elements(snapshot, projection))
    texts_count = 0 if projection.private else len(snapshot.texts)
    if projection.max_elements >= 0 and windows > projection.max_elements:
        return True
    if projection.max_menu >= 0 and menus > projection.max_menu:
        return True
    if projection.max_texts >= 0 and texts_count > projection.max_texts:
        return True
    return windows + menus + texts_count > LARGE_VIEW_THRESHOLD


def render(snapshot: Snapshot, projection: Projection, transcript: str = "") -> str:
    """The planner screen context narrowed to what matters for this command."""
    selected = select_screen(snapshot, projection, transcript)
    lines = snapshot.lines_for(projection, selected.elements, selected.texts, selected.menu)
    return "\n".join(lines)


def element_count(snapshot: Snapshot, projection: Projection, transcript: str = "") -> int:
    """How many window element lines the compressed planner screen sends."""
    return count_window_elements(snapshot, projection, transcript)
