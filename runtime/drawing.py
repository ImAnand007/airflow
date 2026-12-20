from __future__ import annotations

from dataclasses import dataclass

from . import ground, surface
from .binding import Binding
from .consent import selected_rows
from .snapshot import Element, Snapshot


def _paper(snapshot: Snapshot) -> Element | None:
    papers = [element for element in snapshot.elements if element.kind == surface.SURFACE_KIND
              and element.role in surface.SURFACE_ROLES and element.in_web and element.handle is not None
              and not element.seen and not element.offscreen and element.enabled and not element.secure
              and ground.is_frame(element.frame)]
    return papers[0] if len(papers) == 1 else None


def _page(snapshot: Snapshot) -> bool:
    binding = snapshot.binding
    return bool(binding and binding.window is not None and binding.page is not None and binding.url
                and snapshot.app.get("pid") and not snapshot.dialog and not snapshot.scope and not snapshot.context_menu)


@dataclass(frozen=True)
class Destination:
    binding: Binding
    pid: int
    focus: object
    handle: object | None
    frame: tuple[float, ...]


def destination(snapshot: Snapshot, focus: object | None) -> Destination | None:
    """Bind a drawing edit to a foreground document, surface and keyboard owner."""
    if not focus or not snapshot.binding or not _page(snapshot) or selected_rows(snapshot):
        return None
    if any(element.focused and (element.handle != focus or element.secure) for element in snapshot.elements):
        return None

    paper = _paper(snapshot)
    if not paper or focus not in (snapshot.binding.page, paper.handle):
        return None

    return Destination(snapshot.binding, snapshot.app["pid"], focus, paper.handle, tuple(paper.frame))
